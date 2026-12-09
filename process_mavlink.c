/*
 * process_mavlink.c
 *
 * Created on: 26 Jan 2026
 * Author: William Malik
 *
 * Description:
 * Source file for checking & processing incoming mavlink messages.
 */

#include "process_mavlink.h"
#include "engine.h"          // Needed for EngineCtrl typedef
#include "engine_control.h"  // Needed for commandBuffer extern
#include "main.h"
#include <string.h>
#include <math.h>
#include <stdio.h>

// --- Externs ---
extern uint8_t mavlink_dma_buffer[MAVLINK_DMA_BUFFER_SIZE];
extern volatile uint32_t mavlink_dma_tail;

extern uint8_t drone_arm;
extern uint8_t prev_drone_arm;
extern uint8_t now_drone_state;
extern uint8_t prev_drone_state;
extern uint16_t target_speed_m;

extern uint16_t flowmeter_reset_flag;
extern uint16_t paused_signal;
extern uint16_t breakpoint_flag;
extern uint16_t breakpoint_value;
extern uint8_t resume_state;
extern uint8_t manual_flag;
extern uint8_t calibration_go;

// --- Functions ---

void check_incoming_mavlink(void) {
    // 1. Safety Check
    if (huart2.hdmarx == NULL) return;

    // ============================================================
    // AUTO-REPAIR LOGIC
    // ============================================================
    // Check if the UART is in an error state (Overrun, Noise, Framing)
    uint32_t isrflags = READ_REG(huart2.Instance->ISR);

    // If we see an error flag OR if the UART has stopped listening (Ready state)
    if ((isrflags & USART_ISR_ORE) || (isrflags & USART_ISR_NE) ||
        (isrflags & USART_ISR_FE)  || (huart2.RxState == HAL_UART_STATE_READY))
    {
    	// A. Clear the error flags (Unlocking the hardware)
        __HAL_UART_CLEAR_OREFLAG(&huart2);
        __HAL_UART_CLEAR_NEFLAG(&huart2);
        __HAL_UART_CLEAR_FEFLAG(&huart2);
        __HAL_UART_CLEAR_IDLEFLAG(&huart2);

        // B. Abort the stuck transfer to clean up the HAL state
        HAL_UART_AbortReceive(&huart2);

        // C. Reset our buffer tracking (optional, but safer)
        mavlink_dma_tail = 0;

        // D. RESTART DMA (The "Software Reset")
        HAL_UART_Receive_DMA(&huart2, mavlink_dma_buffer, MAVLINK_DMA_BUFFER_SIZE);

        return; // Exit now to let the restart take effect. We will catch data on the next loop.
    }

    // 2. Normal DMA Processing Logic
    uint32_t mavlink_dma_head = (MAVLINK_DMA_BUFFER_SIZE - __HAL_DMA_GET_COUNTER(huart2.hdmarx));

    // 3. Process ALL available data
    while (mavlink_dma_head != mavlink_dma_tail)
    {
        mav_byte = mavlink_dma_buffer[mavlink_dma_tail];
        mavlink_dma_tail = (mavlink_dma_tail + 1) % MAVLINK_DMA_BUFFER_SIZE;

        if(mavlink_parse_char(MAVLINK_COMM_1, mav_byte, &mav_msg, &mav_status))
        {
            process_mavlink_message(&mav_msg);
        }
    }
}

void request_mav_stream(uint16_t messageID){
    mavlink_message_t msg;
    mavlink_msg_command_long_pack(
            MAVLINK_TARGET_SYS_ID,
            MAV_COMP_ID_ONBOARD_COMPUTER,
            &msg,
            1,								// Target System
            MAV_COMP_ID_AUTOPILOT1,			// Target Comp
            MAV_CMD_SET_MESSAGE_INTERVAL,
            0,
            messageID,
            100000,
            0, 0, 0, 0, 0
    );

    uint8_t buf[MAVLINK_MAX_PACKET_LEN];
    uint16_t len = mavlink_msg_to_send_buffer(buf, &msg);
    HAL_UART_Transmit(&huart2, buf, len, 100);
}

void process_mavlink_message(mavlink_message_t* msg) {
      if (msg->sysid != 0 && msg->sysid != 255 && drone_sysid != msg->sysid) {
            drone_sysid = msg->sysid;
      }

  if (msg->msgid == MAVLINK_MSG_ID_NAMED_VALUE_FLOAT) {
    mavlink_named_value_float_t spray_cmd;
    mavlink_msg_named_value_float_decode(msg, &spray_cmd);
    char name[11] = {0};
    strncpy(name, spray_cmd.name, 10);

    if(strcmp(name, "SPOT") == 0){
      send_status_text_with_value("RECEIVED Spot Mission Type!!!, paused_signal", paused_signal, drone_sysid);

      if(paused_signal == 0){
        spray_state = SPRAY_SPOT;
        volume_out= (uint16_t) spray_cmd.value;
        send_status_text_with_value("stm32 SPOT Volume: ", (float)volume_out, drone_sysid);
      }
      else if (paused_signal == 1){
        volume_target = 0;
        spot_volume = 0;
        volume_out = previous_spot_volume;
        resume_state = SPRAY_SPOT;
        htim2.Instance->CCR1 = 1950;

        send_status_text_with_value("stm32 SPOT-Spray REMAINS: ", (float)volume_out, drone_sysid);
      }
    }
    else if(strcmp(name, "MANUAL") == 0){
        htim2.Instance->CCR1 = 1050;
        spray_state = SPRAY_IDLE;
        manual_value = (uint16_t)spray_cmd.value;

        manual_flag = 1;
        if (manual_value == 0){
            manual_mode = 0;
        }
        else if (manual_value == 1){
           manual_mode = 1;
        }
    }
    else if(strcmp(name, "SPEED") == 0){
    	target_speed_m = (uint16_t)spray_cmd.value;
    	send_status_text_with_value("stm32 - Target Drone SPEED", target_speed_m, drone_sysid);
    }
  }
  else if(msg->msgid == MAVLINK_MSG_ID_DEBUG_VECT) {
        mavlink_debug_vect_t packet;
        mavlink_msg_debug_vect_decode(msg, &packet);

        spray_state = SPRAY_BLANKET;

        liters_per_meter = packet.x;
        spray_width      = packet.y;

        // Decode the combined Z value into status + pwm_nozzle
        int32_t combined_value  = (int32_t)packet.z;
        blanket_status          = (uint8_t)(combined_value / 100000);
        pwm_nozzle              = combined_value % 100000;

        first_spray_flag = 1;

        send_status_text_with_value("DEBUG_VECT: pwm_nozzle", pwm_nozzle, drone_sysid);
        send_status_text_with_value("DEBUG_VECT: blanket_status", (float)blanket_status, drone_sysid);
        send_status_text_with_value("DEBUG_VECT: spray_width", spray_width, drone_sysid);
        send_status_text_with_value("DEBUG_VECT: liters_per_meter", liters_per_meter, drone_sysid);
  }
  else if(msg->msgid == MAVLINK_MSG_ID_GLOBAL_POSITION_INT) {
      mavlink_global_position_int_t gpos;
      mavlink_msg_global_position_int_decode(msg, &gpos);
      float vx = gpos.vx * 0.01f;
      float vy = gpos.vy * 0.01f;
      ground_speed = sqrtf(vx*vx + vy*vy);
  }
  else if (msg->msgid == MAVLINK_MSG_ID_RC_CHANNELS) {
        mavlink_rc_channels_t rc_raw;
        mavlink_msg_rc_channels_decode(msg, &rc_raw);

        manual_pwm = rc_raw.chan8_raw;
        if (manual_pwm < 1050) manual_pwm = 1050;
        if (manual_pwm > 1950) manual_pwm = 1950;

        manual_nozzle = rc_raw.chan7_raw;
        if (manual_nozzle < 1050) manual_nozzle = 1050;
        if (manual_nozzle > 1950) manual_nozzle = 1950;

        flowmeter_reset_flag = (rc_raw.chan11_raw >= 1950) ? 1 : 0;
        calibration_go = (rc_raw.chan12_raw >= 1950) ? 1 : 0;
        if (calibration_go == 1) {
            calibration_flag = 1;
        }
  }
  else if (msg->msgid == MAVLINK_MSG_ID_NAMED_VALUE_INT) {
      mavlink_named_value_int_t engine_cmd;
      mavlink_msg_named_value_int_decode(msg, &engine_cmd);

      char name[11] = {0};
      strncpy(name, engine_cmd.name, 10);

      if(strcmp(name, "BREAKPOINT") == 0){
          breakpoint_value = engine_cmd.value;
          breakpoint_flag = 1;
      }
      else if(strcmp(name, "FULLCALIB") == 0){
    	  //For the calibration button on AGC to run the full pump calibration process

    	  calibration_go = engine_cmd.value;
    	  calibration_flag = 1;
      }
      else {
          // commandBuffer is now extern from engine_control.h
          decode_engine_mavlink(&commandBuffer, engine_cmd);
      }
  }
  else if (msg->msgid == MAVLINK_MSG_ID_HEARTBEAT) {

	  // 1. Decode the heartbeat message to access its fields
      mavlink_heartbeat_t heartbeat;
      mavlink_msg_heartbeat_decode(msg, &heartbeat);

      // Filter: Only process heartbeats from the Drone (SysID 1, CompID 1)
      if (msg->sysid == drone_sysid && msg->compid == 1) {

          prev_drone_arm = drone_arm;
          // 2. Check the base_mode bitmask for the ARMED flag
          if (heartbeat.base_mode & MAV_MODE_FLAG_SAFETY_ARMED) {
              drone_arm = 1;

          } else {
              drone_arm = 0;

          }

          if (drone_arm == 1 && prev_drone_arm != 1){
        	  // From DISARM --> ARMED
        	  flowmeter_reset_flag = 1;
          }

          if (initialized == 0) {
              request_mav_stream(MAVLINK_MSG_ID_GLOBAL_POSITION_INT);
              request_mav_stream(MAVLINK_MSG_ID_RC_CHANNELS);
              request_mav_stream(MAVLINK_MSG_ID_EXTENDED_SYS_STATE);

              initialized = 1;
          }
          HAL_GPIO_TogglePin(GPIOA, GPIO_PIN_8);
      }
  }
  else if (msg->msgid == MAVLINK_MSG_ID_EXTENDED_SYS_STATE) {
      mavlink_extended_sys_state_t sys_state;
      mavlink_msg_extended_sys_state_decode(msg, &sys_state);

      // Check if the received state is different from the current known state
      if (now_drone_state != sys_state.landed_state) {

    	  // 1. Record the Previous State BEFORE updating the current one
    	  prev_drone_state = now_drone_state;

          // 2. Update the Current State
          now_drone_state = sys_state.landed_state;
      }
  }
}
