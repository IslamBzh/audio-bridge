# Audio Bridge на Ubuntu Server 24.04

Проект на Mac можно проверять без настоящей колонки; инструкция ниже предназначена **для выделенного Linux-мини-ПК**. Не запускайте установщик на macOS или на общем сервере. Bluetooth-колонка должна быть рядом с Linux-хостом, а не с телефоном или Mac.

## 1. Установить зависимости

Нужны BlueZ, PipeWire, WirePlumber (на Noble 0.4), плагин Bluetooth и Pulse-совместимые утилиты. Установите Docker Engine + Compose v2 [по инструкции Docker для Ubuntu](https://docs.docker.com/engine/install/ubuntu/), если их ещё нет.

```sh
sudo apt-get update
sudo apt-get install bluez pipewire pipewire-pulse wireplumber libspa-0.2-bluetooth pulseaudio-utils dbus-user-session python3
sudo systemctl enable --now bluetooth.service
```

Выберите отдельного обычного пользователя для работы с устройством; управляйте им через локальный вход или SSH и убедитесь, что BlueZ доступен этому пользователю. Не выдавайте web-процессу sudo или доступ к системной шине через контейнер. Для Compose с обычным системным Docker доступ его сокету эквивалентен root ([предупреждение Docker](https://docs.docker.com/engine/install/linux-postinstall/)); не включайте туда непривилегированных пользователей на общем сервере. Для аппаратного MVP поддерживается системный Docker на выделенной машине. Rootless host networking этим прогоном не проверен.

Из корня репозитория, **как обычный выбранный пользователь**, не через sudo:

```sh
./scripts/install.sh --headless
systemctl --user enable --now pipewire.socket pipewire-pulse.socket wireplumber.service
systemctl --user restart wireplumber.service pipewire-pulse.service
pactl info
bluetoothctl show
```

Установщик готовит локальный `.env`, закрытый каталог кэша и systemd-юниты, не включает сервисы автоматически. `--headless` ставит пользовательский override WirePlumber: Bluetooth не зависит от графической сессии. На машине с несколькими аудиосессиями не используйте этот флаг без проверки; можно запустить установщик без него. [Настройка WirePlumber 0.4 → 0.5](https://pipewire.pages.freedesktop.org/wireplumber/daemon/configuration/migration.html).

Если `bluetoothctl show` не видит контроллер, сначала проверить адаптер, блокировку rfkill и `systemctl status bluetooth`; не добавлять обходных правил D-Bus с широким доступом. Если адаптер заблокирован аппаратно, снимите блокировку вручную.

## 2. Подключить колонку и проверить A2DP

Включите pairing mode на самой колонке. Веб-панель (локальная, Linux):

```sh
systemctl --user start audio-bridge-web.service
```

На самом хосте откройте `http://127.0.0.1:8765`. C Mac используйте SSH-туннель на уже настроенный доступ:

```sh
ssh -N -L 127.0.0.1:8765:127.0.0.1:8765 audio-user@linux-host
```

Откройте тот же адрес на Mac. Не открывайте порт панели наружу. Нажмите «Поиск», выберите колонку, затем подключите её. Для колонок с физическим PIN или подтверждением используйте интерактивный агент `bluetoothctl`; веб-MVP рассчитан на колонки с обычным режимом Just Works / NoInputNoOutput.

CLI без UI: запустите `bluetoothctl --timeout 12 scan on`, затем `./scripts/bluetooth-pair.sh AA:BB:CC:DD:EE:FF`, подставив **адрес своей колонки**. Если уже сопряжена, используйте `./scripts/bluetooth-reconnect.sh --select AA:BB:CC:DD:EE:FF`.

```sh
./scripts/audio-test.sh
```

Тест подаёт короткий тихий сигнал **по тому же маршруту, что и Spotify**. Spotify пишет в отдельный Pulse sink; скрипт соединяет его только с выбранным A2DP-выводом и не выбирает системный вывод за другие приложения. При отсутствии маршрута тест завершается ошибкой; поток Spotify остаётся на бесшумном sink (а не переводится намеренно на другие динамики). Физическое поведение при отключении адаптера / колонки ещё требуется проверить на целевом Linux. Чтобы забыть выбор для автоподключения, используйте `./scripts/bluetooth-reconnect.sh --forget AA:BB:CC:DD:EE:FF`. Это не удаляет сопряжение BlueZ.

## 3. Spotify Connect и автозапуск

```sh
docker compose pull
systemctl --user start audio-bridge-spotify.service
journalctl --user -u audio-bridge-spotify.service -f
```

На телефоне в той же доверенной локальной сети откройте список устройств Spotify, выберите «Audio Bridge» и запустите трек. Исходящий интернет нужен самому Linux-хосту. Не перенаправляйте из интернета TCP-порт `ZEROCONF_PORT` (по умолчанию 24879) или UDP 5353 mDNS. В режиме обнаружения другие подходящие аккаунты в той же LAN могут видеть приёмник; изолируйте его от гостевой сети.

**Важно:** появление приёмника в списке не подтверждает воспроизведение. Нужен Spotify Premium, а upstream librespot [фиксирует известную несовместимость части аккаунтов](https://github.com/librespot-org/librespot#readme) с ошибкой выдачи ключа `audio key error 0 1`. Это не проблема маршрута Bluetooth, которую можно исправить настройками. Не сохраняйте пароли или токены в Compose, `.env` или логах. Spotify может оставить приватные данные авторизации в `data/spotify`; не публикуйте каталог.

Только после успешной ручной проверки включите автозапуск:

```sh
sudo loginctl enable-linger "$(id -un)"
systemctl --user enable --now audio-bridge-spotify.service audio-bridge-reconnect.timer
# Панель опционально
systemctl --user enable --now audio-bridge-web.service
```

На месте проверьте: перезагрузка без логина; отдельно питание колонки; разрыв и возврат сети. При перерыве воспроизведение может потребовать повторного выбора приёмника в приложении Spotify, даже если сервис сам поднялся.

Для остановки:

```sh
systemctl --user disable --now audio-bridge-reconnect.timer audio-bridge-spotify.service audio-bridge-web.service
```

Не стирайте состояние Spotify и не выключайте linger автоматически: они могут пригодиться или использоваться другими пользовательскими задачами.

## Зависимости, лицензии и границы проверки

[Контейнер GioF71](https://github.com/GioF71/librespot-docker) (код обвязки Apache-2.0, образ содержит отдельно лицензированные пакеты Debian) и [librespot](https://github.com/librespot-org/librespot) (MIT) подключаются отдельно; Compose фиксирует мультиархитектурный OCI digest для Linux x86_64/arm64/armv7. Системные BlueZ (GPL/LGPL), [PipeWire](https://gitlab.freedesktop.org/pipewire/pipewire) (MIT) и WirePlumber (MIT) остаются на хосте, к проекту не копируются. Spotify Connect — название совместимости, проект не официальный клиент Spotify.

На Mac Docker запускает Linux-контейнеры в VM, поэтому прохождение проверки Compose или контейнерного smoketest не означает доступ к Bluetooth macOS, mDNS на физической LAN или работоспособность Spotify-аккаунта.

### Аппаратно-независимая проверка PipeWire

Из корня репозитория. Сборка тестового образа скачивает пакеты Ubuntu, а сам тест запускается без сети, Bluetooth-устройств и доступа на запись к проекту. Проверяются настоящие PipeWire/PulseAudio и WirePlumber; вывод Bluetooth заменён синтетическим узлом A2DP, `bluetoothctl` заменён заглушкой.

```sh
docker build -t audio-bridge-noble-qa:local - < qa/pipewire-noble.Dockerfile
docker run --rm --network none --read-only --tmpfs /tmp:rw,exec,mode=1777 \
  --mount "type=bind,src=$PWD,dst=/src,readonly" -i audio-bridge-noble-qa:local \
  dbus-run-session -- bash < qa/pipewire-noble.sh
```
