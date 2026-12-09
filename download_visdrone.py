from ultralytics import YOLO

# Load YOLOv8 nano model
model = YOLO("yolov8n.pt")

# This will automatically download VisDrone dataset
model.train(
    data="VisDrone.yaml",
    epochs=1,
    imgsz=640
)
