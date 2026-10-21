# Web image for the CRM: builds the React app, then serves it from nginx,
# which also proxies /api to the backend container, so the browser talks to
# one origin and the API needs no CORS setup. Used by docker-compose.yml at
# the repository root; also runs on any container host.
#
# Branding is baked in at build time (Create React App reads REACT_APP_* when
# it builds), so each business gets its own image from the same code:
#   docker build --build-arg REACT_APP_PRODUCT_NAME="Sunrise CRM" frontend/

FROM node:20-alpine AS build
WORKDIR /src
COPY package.json package-lock.json ./
RUN npm ci --legacy-peer-deps --no-audit --no-fund
COPY . .

ARG REACT_APP_PRODUCT_NAME=""
ARG REACT_APP_LOGO_LETTER=""
ARG REACT_APP_HERO_TAGLINE=""
ARG REACT_APP_HERO_HEADLINE=""
ARG REACT_APP_HERO_COPY=""
ARG REACT_APP_HERO_IMAGE=""
ARG REACT_APP_UI_SHELL=""
ARG REACT_APP_ENV=""
ENV REACT_APP_PRODUCT_NAME=$REACT_APP_PRODUCT_NAME \
    REACT_APP_LOGO_LETTER=$REACT_APP_LOGO_LETTER \
    REACT_APP_HERO_TAGLINE=$REACT_APP_HERO_TAGLINE \
    REACT_APP_HERO_HEADLINE=$REACT_APP_HERO_HEADLINE \
    REACT_APP_HERO_COPY=$REACT_APP_HERO_COPY \
    REACT_APP_HERO_IMAGE=$REACT_APP_HERO_IMAGE \
    REACT_APP_UI_SHELL=$REACT_APP_UI_SHELL \
    REACT_APP_ENV=$REACT_APP_ENV \
    CI=false
RUN npm run build

FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /src/build /usr/share/nginx/html
EXPOSE 80
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD wget -qO- http://127.0.0.1/healthz || exit 1
