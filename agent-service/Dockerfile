FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    CPH_HOST=0.0.0.0 \
    CPH_PORT=8787 \
    CPH_LOG_DIR=/app/logs

WORKDIR /app

# 先装依赖再拷代码，充分利用构建缓存
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py supervisor.py ./
COPY probe_files/ ./probe_files/

RUN mkdir -p /app/logs /app/config && chmod -R 777 /app/logs /app/config

EXPOSE 8787

# 容器内只跑 webhook 服务；隧道/注册由宿主机 supervisor 负责
CMD ["python", "app.py"]
