# One container: a Node stage builds Filament's Tailwind 4 assets, then a PHP CLI runtime
# serves the panel with `php artisan serve` (research D-15). No nginx/PHP-FPM — a single-operator
# local panel with no inbound network does not need the extra process.

FROM node:22-alpine AS assets
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY vite.config.js ./
COPY resources ./resources
RUN npm run build

FROM php:8.4.27-cli-trixie
RUN apt-get update && apt-get install -y --no-install-recommends \
        libpq-dev \
        libzip-dev \
        libicu-dev \
        unzip \
    && docker-php-ext-install pdo_pgsql pgsql zip intl \
    && rm -rf /var/lib/apt/lists/*
COPY --from=composer:2 /usr/bin/composer /usr/bin/composer

WORKDIR /app

COPY composer.json composer.lock ./
RUN composer install --no-dev --no-interaction --no-scripts --no-progress

COPY . .
COPY --from=assets /app/public/build ./public/build
RUN composer dump-autoload --optimize --no-dev

# CM-M2 (FR-1537): the file of a reply. The production image has the same in docker/prod/php.ini.
RUN printf 'upload_max_filesize = 100M\npost_max_size = 101M\n' > "$PHP_INI_DIR/conf.d/zz-uploads.ini"

# CM-M2 (D-CM-53): a new volume takes its owner from here. The same in every image that mounts it.
RUN install -d -o 10001 -g 10001 -m 0750 /uploads

EXPOSE 8080

CMD ["php", "artisan", "serve", "--host=0.0.0.0", "--port=8080"]
