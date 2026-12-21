FROM nginx:1.27-alpine
COPY web/ /usr/share/nginx/html/
COPY docker/40-bridge-config.sh /docker-entrypoint.d/40-bridge-config.sh
RUN chmod +x /docker-entrypoint.d/40-bridge-config.sh
