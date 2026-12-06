FROM python:3.11-slim

WORKDIR /app

# Copia los requerimientos y los instala
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copia TODO el resto de archivos (incluyendo app_final.py y la carpeta templates)
COPY . .

# Expone el puerto (Render lo mapeará automáticamente)
EXPOSE 5000

CMD ["python", "app_final.py"]
