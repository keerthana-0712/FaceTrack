FROM node:22-alpine
WORKDIR /app
COPY package.json package-lock.json* ./
RUN npm install --omit=dev
COPY bridge.js .
RUN mkdir -p /app/auth_info
EXPOSE 3001
CMD ["node", "bridge.js"]
