# «Отметка» на Yandex Cloud и в VK Mini Apps

Одна виртуальная машина запускает весь проект: Caddy принимает HTTPS, FastAPI отдаёт React и API, SQLite хранит данные в постоянном томе Docker. Для проекта уже есть `Dockerfile` и `compose.yaml`. Дальше команды с пометкой **Mac** запускаются на твоём компьютере, а команды **ВМ** — после входа по SSH.

## 1. Подключись к серверу

Текущая ВМ называется `qr`, публичный IP по данным из консоли — `130.193.44.27`. Внутренний адрес `qr.ru-central1.internal` недоступен пользователям ВК.

**Mac.** Установи [Yandex Cloud CLI](https://yandex.cloud/ru/docs/cli/operations/install-cli), открой новый терминал и выполни:

```bash
yc init
yc compute instance list
yc compute ssh --name qr
```

В `yc init` выбери облако и каталог, в котором находится `qr`. Если ВМ не видна в списке, проверь выбранный каталог. Если подключение зависает, проверь, что в привязанной к ВМ группе безопасности разрешён TCP `22` от твоего внешнего IP. Если появляется ошибка прав, смотри [роли для OS Login](https://yandex.cloud/ru/docs/compute/operations/vm-connect/os-login). Для установки пакетов на ВМ нужен `sudo`; при OS Login его даёт `compute.osAdminLogin`. Если SSH показывает новый отпечаток, проверь, что он принадлежит твоей ВМ, прежде чем его принимать.

**ВМ.** Проверь систему и свободное место:

```bash
cat /etc/os-release
free -h
df -h /
```

## 2. Подготовь ОС и сеть для публикации

Два ядра и 2 ГБ памяти подходят для небольшого пилота. Указанная Ubuntu 18.04 не входит в [текущий список поддерживаемых Ubuntu для Docker Engine](https://docs.docker.com/engine/install/ubuntu/). Для пустого стенда проще использовать [Ubuntu 24.04 LTS с OS Login](https://yandex.cloud/en/marketplace/products/yc/ubuntu-2404-lts-oslogin), с SSD **20–25 ГБ**: на 10 ГБ образы и кэш сборки могут занять большую часть диска. Если создаёшь замену, проверь, что на старой ВМ нет нужных данных, и используй фактические имя и публичный IP новой. Две ВМ для приложения не нужны.

**ВМ.** На Ubuntu 24.04 установи Docker Engine и плагин Compose по [официальной инструкции Docker, раздел Apt repository](https://docs.docker.com/engine/install/ubuntu/#install-using-the-apt-repository). Проверь установку:

```bash
sudo docker compose version
```

**Консоль Yandex Cloud.** В группе безопасности ВМ разреши входящий TCP `80` и `443` из интернета, а `22` — со своего внешнего IP. Порт `8000` оставь внутренним: Compose публикует его только на `127.0.0.1`. Если у группы исходящий трафик ограничен, серверу также нужен исходящий доступ для DNS, загрузки пакетов и выпуска сертификата. [Группы безопасности Yandex Cloud](https://yandex.cloud/ru/docs/vpc/concepts/security-groups).

## 3. Перенеси код с Mac на ВМ

Архив включает только файлы, необходимые для сборки, и шаблон настроек. Локальный `backend/.env`, база со списком 4415 и старые отчёты в него не входят.

**Mac, в корне проекта.** Для последующих обновлений архив можно пересобрать, указав свободное имя файла:

```bash
bash scripts/package-deploy.sh /tmp/otmetka-source.tar.gz
```

Для отправки архива с OS Login можно [экспортировать временный SSH-сертификат](https://yandex.cloud/ru/docs/compute/operations/vm-connect/os-login-export-certificate). Он действителен один час:

```bash
yc compute ssh certificate export
```

Вставь в команду SCP полный путь из строки `Identity:` (без окончания `-cert.pub`), свой логин OS Login и текущий публичный IP. Логин можно проверить командой `whoami` внутри SSH-сессии.

```bash
scp -i "/ПУТЬ/ИЗ/СТРОКИ/Identity" /tmp/otmetka-source.tar.gz ЛОГИН@130.193.44.27:~/
```

Если у тебя уже настроен обычный SSH-ключ в профиле OS Login, можешь использовать его вместо временного сертификата. [Передача файлов через SCP](https://yandex.cloud/ru/docs/compute/operations/vm-connect/scp-sftp).

## 4. Запусти приложение

В [кабинете разработчика ВКонтакте](https://vk.com/apps?act=manage) создай мини-приложение. Понадобятся ID приложения, его защищённый ключ и числовой VK ID аккаунта, который будет тестировать кабинет преподавателя.

**ВМ.** Распакуй архив, создай файл настроек на сервере и открой его редактором:

```bash
mkdir -p ~/otmetka
tar -xzf ~/otmetka-source.tar.gz -C ~/otmetka
cd ~/otmetka
cp -n backend/.env.example backend/.env
chmod 600 backend/.env
nano backend/.env
```

В `backend/.env` поставь свои значения:

```dotenv
APP_MODE=vk
VK_APP_ID=12345678
VK_APP_SECRET=ВСТАВЬ_ЗАЩИЩЁННЫЙ_КЛЮЧ
TEACHER_VK_ID=123456789
```

Защищённый ключ вводи только на ВМ. Затем собери и запусти:

```bash
sudo docker compose up -d --build
sudo docker compose ps
curl -fsS http://127.0.0.1:8000/api/health
```

Если проверка не проходит, посмотри `sudo docker compose logs --tail=80 app`. При обновлениях сохраняй том `attendance-data`: обычный `docker compose down` его сохраняет, флаг `-v` удаляет вместе с базой.

## 5. Включи HTTPS

Понадобится публичный домен или поддомен; можно использовать уже имеющийся. Укажи в DNS запись **A** на публичный IPv4 ВМ. Если адрес динамический и должен переживать остановку ВМ, [сделай его статическим](https://yandex.cloud/ru/docs/compute/operations/vm-control/vm-set-static-ip): у статического адреса есть отдельная тарификация.

**ВМ.** После установки [Caddy](https://caddyserver.com/docs/install#debian-ubuntu-raspbian) открой `sudo nano /etc/caddy/Caddyfile` и укажи свой домен вместо примера:

```caddyfile
qr.example.org {
    reverse_proxy 127.0.0.1:8000
}
```

Не включай журнал HTTP-запросов без настройки скрытия параметров входа ВК. Проверь конфигурацию и перезагрузи службу:

```bash
sudo caddy validate --config /etc/caddy/Caddyfile
sudo systemctl reload caddy
```

При корректном DNS и доступных `80`/`443` Caddy [сам получит сертификат](https://caddyserver.com/docs/automatic-https). С Mac проверь `curl -fsS https://ТВОЙ-ДОМЕН/api/health`. Если по HTTPS открывается сообщение «Откройте во ВКонтакте», это ожидаемо: при прямом заходе параметры входа ВК не передаются.

## 6. Подключи мини-приложение

В настройках VK Mini Apps укажи `https://ТВОЙ-ДОМЕН/` в поле адреса приложения или адреса для разработки. [Как VK передаёт параметры запуска по этому URL](https://github.com/VKCOM/vk-apps-launch-params#как-параметры-запуска-попадают-в-приложение). Открой приложение внутри ВК из аккаунта с указанным `TEACHER_VK_ID`.

В кабинете преподавателя открой **Группы → 4415**. Там можно внести локальный список через «Вставить список» и привязать числовые VK ID участников. Для первой проверки достаточно аккаунта преподавателя и одного тестового студента. Проверь: создать занятие → сканировать QR со студенческого аккаунта → закрыть занятие → скачать Excel. [Подробнее о настройке VK и импорте группы](VK.md).
