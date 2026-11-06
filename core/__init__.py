"""Core logic for the recipe agent.

Rule: nothing in this package may import Streamlit. The UI (app.py, pages/)
calls into core/, never the other way around. That keeps the logic testable
and lets the two of you work in separate files.
"""
from dotenv import load_dotenv

load_dotenv()  # reads .env from the project root, if present
