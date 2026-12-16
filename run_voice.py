"""Run the restricted voice receiver on loopback; reverse-proxy only port 8002."""
import uvicorn

if __name__ == "__main__":
    uvicorn.run("relay.voice_gateway:app", host="127.0.0.1", port=8002)
