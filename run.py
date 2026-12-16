"""Run from any working directory: python path/to/relay/run.py."""
import uvicorn

if __name__ == "__main__":
    uvicorn.run("relay.app:app", host="127.0.0.1", port=8000)
