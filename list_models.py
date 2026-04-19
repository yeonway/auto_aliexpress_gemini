import os
from google import genai
from dotenv import load_dotenv

load_dotenv()
client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

for m in client.models.list():
    # m.name 예: "models/gemini-3-flash-preview"
    print(m.name, getattr(m, "supported_generation_methods", None))
