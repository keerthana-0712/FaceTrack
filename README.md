# FaceTrack Python Backend

## Setup & Run

1. Install dependencies:
   ```
   pip install -r requirements.txt
   ```

2. (Optional) Create a `.env` file for Twilio WhatsApp notifications:
   ```
   TWILIO_ACCOUNT_SID=ACxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
   TWILIO_AUTH_TOKEN=your_auth_token_here
   TWILIO_WHATSAPP_FROM=whatsapp:+14155238886
   ```

3. Start the server:
   ```
   uvicorn server:app --reload --port 8000
   ```

4. Open your browser at: http://localhost:8000
current - http://localhost:8080/

## Notes
- The SQLite database (`facetrack.db`) is created automatically in the same folder.
- The frontend (`index.html`) must be in the same folder as `server.py`.

- credentials pettali
- sql change cheyali (postgresql)
- twilio activate cheyali
- 