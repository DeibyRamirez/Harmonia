import os
from crewai import LLM

# Evita validaciones innecesarias al usar un modelo local
os.environ.setdefault("OPENAI_API_KEY", "NA")

# Configuración del modelo local en Ollama
llm_ollama = LLM(
    model="ollama/llama3",
    base_url="http://localhost:11434",
    temperature=0.3,
)