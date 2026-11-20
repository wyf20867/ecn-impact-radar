# ECN 影响雷达｜前端静态构建 + Nginx 托管（多阶段）
# 红线：静态资源与 API 同源于工厂内网地址，不对外网暴露；无真实密钥进入前端产物。
FROM node:20-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM nginx:1.27-alpine
# 用项目 nginx 配置：业务前缀反代后端 + SPA 路由回退 + PDF 放行
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
