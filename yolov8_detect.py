import cv2
from ultralytics import YOLO
from config import CAMERA_STREAM

# load model
model = YOLO("weights.pt")

# stream from jetson camera
cap = cv2.VideoCapture(CAMERA_STREAM)

while True:
    ret, frame = cap.read()
    if not ret:
        break

    results = model(frame)

    # Draw only balloon detections with small text
    for r in results:
        for box in r.boxes:
            cls_id = int(box.cls[0])
            class_name = r.names[cls_id]
            if class_name != "balloon":
                continue
            x1, y1, x2, y2 = map(int, box.xyxy[0])
            confidence = float(box.conf[0])
            
            label = f"{class_name} {confidence:.2f}"
            cv2.rectangle(frame, (x1, y1), (x2, y2), (0,255,0), 2)
            cv2.putText(frame, label, (x1, y1-5),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.4,
                        (0,255,0),
                        1)

    cv2.imshow("YOLO Detection", frame)

    if cv2.waitKey(1) & 0xFF == 27:
        break

cap.release()
cv2.destroyAllWindows()