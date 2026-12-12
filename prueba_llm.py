from configuracion import llm_ollama

respuesta = llm_ollama.call("Responde en una sola frase corta: ¿estás listo para trabajar?")
print(respuesta)