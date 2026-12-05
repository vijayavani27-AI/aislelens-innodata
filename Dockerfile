FROM python:3.13-slim
WORKDIR /benchmark
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY aislelens.py test_aislelens.py ./
COPY sample/ sample/
CMD ["python", "-m", "unittest", "-v"]
