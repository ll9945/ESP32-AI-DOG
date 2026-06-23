
from aip import AipFace, AipImageClassify
import cv2
import base64
import time
import threading
import socket
import json
from picamera2 import Picamera2
from PIL import Image, ImageDraw, ImageFont
import numpy as np

APP_ID = "122810070"
API_KEY = "1PufJ7XLsYdze64Hw3CQrbPn"
SECRET_KEY = "3F53kqZfuTPvI3aFUEl9haReaq4NSBJ5"

ESP32_IP = "192.168.43.182"
ESP32_PORT = 8888
udp_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
udp_socket.setblocking(False)

GROUP_ID = "DKD"
face_client = AipFace(APP_ID, API_KEY, SECRET_KEY)
face_data = {"l": 0, "t": 0, "w": 0, "h": 0, "score": 0}
send_unlock_flag = False
face_rec_enable = True
face_record_time = None
FACE_CLOSE_DELAY = 3

animal_client = AipImageClassify(APP_ID, API_KEY, SECRET_KEY)
animal_name = ""
animal_score = 0.0

plant_name = ""
plant_score = 0.0
last_sent = ""

FONT_PATH = "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf"
font = ImageFont.truetype(FONT_PATH, 24)

run_recognition = True

def recognition_thread():
    global face_data, animal_name, animal_score, plant_name, plant_score, run_recognition
    global face_rec_enable, face_record_time
    while run_recognition:
        time.sleep(1.0)
        if not hasattr(recognition_thread, 'last_frame'):
            continue
        frame = recognition_thread.last_frame

        animal_name = ""
        animal_score = 0.0
        plant_name = ""
        plant_score = 0.0

        try:
            _, buffer = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 30])
            img_base64 = base64.b64encode(buffer).decode()
            img_bytes = buffer.tobytes()

            if face_rec_enable:
                detect_res = face_client.detect(img_base64, "BASE64", {"max_face_num": 1})
                if detect_res.get("error_code") == 0:
                    face = detect_res["result"]["face_list"][0]
                    loc = face["location"]
                    face_data["l"] = int(loc["left"])
                    face_data["t"] = int(loc["top"])
                    face_data["w"] = int(loc["width"])
                    face_data["h"] = int(loc["height"])

                    search_res = face_client.search(img_base64, "BASE64", GROUP_ID)
                    if search_res.get("error_code") == 0:
                        face_data["score"] = search_res["result"]["user_list"][0]["score"]
                    continue
        except:
            face_data = {"l": 0, "t": 0, "w": 0, "h": 0, "score": 0}

        try:
            animal_res = animal_client.animalDetect(img_bytes)
            if "result" in animal_res and len(animal_res["result"]) > 0:
                top = animal_res["result"][0]
                temp_name = top["name"]
                temp_score = float(top["score"])
                if temp_name != "\u975e\u52a8\u7269" and temp_name != "" and temp_score > 0:
                    animal_name = temp_name
                    animal_score = temp_score
                else:
                    animal_name = ""
                    animal_score = 0.0
            else:
                animal_name = ""
                animal_score = 0.0
        except:
            pass

        try:
            plant_res = animal_client.plantDetect(img_bytes)
            if "result" in plant_res and len(plant_res["result"]) > 0:
                top = plant_res["result"][0]
                temp_name = top["name"]
                temp_score = float(top["score"])
                if temp_name != "\u975e\u690d\u7269" and temp_name != "" and temp_score > 0:
                    plant_name = temp_name
                    plant_score = temp_score
                else:
                    plant_name = ""
                    plant_score = 0.0
            else:
                plant_name = ""
                plant_score = 0.0
        except:
            pass

picam2 = Picamera2()
config = picam2.create_preview_configuration(
    main={"size": (640, 480)},
    controls={"FrameRate": 30},
    buffer_count=1
)
picam2.configure(config)
picam2.start()

thread = threading.Thread(target=recognition_thread, daemon=True)
thread.start()

prev_time = time.time()

try:
    while True:
        frame = picam2.capture_array()
        frame = cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
        recognition_thread.last_frame = frame.copy()

        current_time = time.time()
        fps = 1 / (current_time - prev_time)
        prev_time = current_time
        cv2.putText(frame, f"FPS: {int(fps)}", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 255), 2)

        if face_record_time is not None and time.time() - face_record_time >= FACE_CLOSE_DELAY:
            face_rec_enable = False
            face_data = {"l": 0, "t": 0, "w": 0, "h": 0, "score": 0}

        l, t, w, h, score = face_data.values()
        if score > 70:
            cv2.rectangle(frame, (l, t), (l + w, t + h), (0, 255, 0), 2)
            cv2.putText(frame, f"Master {int(score)}", (l, t - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
            if not send_unlock_flag:
                unlock_data = {"command": "unlock"}
                json_data = json.dumps(unlock_data).encode('utf-8')
                try:
                    udp_socket.sendto(json_data, (ESP32_IP, ESP32_PORT))
                    print(json_data.decode('utf-8'))
                    send_unlock_flag = True
                    face_record_time = time.time()
                except Exception as e:
                    print("UDP send error (unlock):", e)
        elif score > 0:
            cv2.rectangle(frame, (l, t), (l + w, t + h), (0, 0, 255), 2)
            cv2.putText(frame, f"Stranger {int(score)}", (l, t - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)
            send_unlock_flag = False
        else:
            send_unlock_flag = False

        if animal_score > 0 and animal_name != "":
            cv2.putText(frame, f"Score: {animal_score:.2f}", (10, 110), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 0, 0), 2)
            pil_img = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
            draw = ImageDraw.Draw(pil_img)
            draw.text((10, 70), animal_name, font=font, fill=(255, 0, 0))
            frame = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)
            
            if animal_name != last_sent:
                send_data = {"name": animal_name, "confidence": round(animal_score, 2)}
                try:
                    udp_socket.sendto(json.dumps(send_data).encode(), (ESP32_IP, ESP32_PORT))
                    print("Send:", send_data)
                    last_sent = animal_name
                except Exception as e:
                    print("UDP send error (animal):", e)

        if plant_score > 0 and plant_name != "":
            cv2.putText(frame, f"Score: {plant_score:.2f}", (10, 190), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
            pil_img = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
            draw = ImageDraw.Draw(pil_img)
            draw.text((10, 150), plant_name, font=font, fill=(0, 255, 0))
            frame = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)
            
            if plant_name != last_sent:
                send_data = {"name": plant_name, "confidence": round(plant_score, 2)}
                try:
                    udp_socket.sendto(json.dumps(send_data).encode(), (ESP32_IP, ESP32_PORT))
                    print("Send:", send_data)
                    last_sent = plant_name
                except Exception as e:
                    print("UDP send error (plant):", e)

        cv2.imshow('Recognition', frame)
        if cv2.waitKey(1) & 0xFF == ord('q'):
            break

finally:
    run_recognition = False
    udp_socket.close()
    picam2.stop()
    cv2.destroyAllWindows()