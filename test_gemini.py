import os
from dotenv import load_dotenv
from google import genai

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"), override=True)

key = (os.getenv("GEMINI_API_KEY") or "").strip()
print("Length:", len(key))
print("First 4:", key[:4])
print("Last 2:", key[-2:])

client = genai.Client(api_key=key)
print(client.models.generate_content(model="gemini-3.5-flash-lite", contents="Say hi").text)