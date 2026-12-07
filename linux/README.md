# CryGUARD: техническое руководство для Arch-based Linux

Основная инструкция, **установка одной командой**, управление значком и команды запуска/остановки находятся в [главном README](../README.md). Поддерживаются Arch Linux, CachyOS и другие Arch-based системы с systemd и совместимыми пакетами.

## Ручная установка

```bash
git clone https://github.com/DarolCup/CryGUARD.git
cd CryGUARD/linux
sudo pacman -S --needed base-devel python nftables iproute2 gtk4 python-gobject polkit polkit-gnome libappindicator
makepkg -si
sudo cryguard start
cryguard tray
```

Для плавающего окна в niri выполни `cryguard setup-niri` без sudo. Установщик одной командой делает это сам в сессии niri. В конфиг добавляется include на `cryguard-window.kdl`, содержащий точное совпадение app-id и `open-floating true`, размер 820×540. Перед изменением сохраняется резервная копия, после выполняется `niri validate`; отклонённые изменения откатываются. Пример правила: [`integrations/cryguard-window.kdl`](integrations/cryguard-window.kdl).

`makepkg` выполняется обычным пользователем. PKGBUILD собирает локальное содержимое `linux/`, не использует AUR. Пакет устанавливает файлы; при ручной установке службы сами не включаются. Команда `start` включает их и защиту. `off` сохраняет OFF, оставляя daemon; `stop` сохраняет OFF, останавливает и отключает системные службы.

## Конфигурация

`/etc/cryguard/config.toml` принадлежит root. Параметры:

```toml
wireguard = true
extra_networks = []
protected_uids = []

# Для all добавь свой IP/порт/протокол:
# [[endpoints]]
# address = "203.0.113.10"
# port = 443
# protocol = "tcp"
```

`extra_networks` — дополнительные IP-сети, которые нужно блокировать вне VPN в `ai`, например `["198.51.100.0/24", "2001:db8:1234::/48"]`.

`protected_uids` — числовые UID пользователей, чей **весь** внешний трафик блокируется вне VPN в `ai`, например `[1001]`. Узнать UID: `id -u имя`. Это не PID и не имя исполняемого файла. Если указать обычного пользователя рабочего стола, ограничения затронут все его приложения. Локальный прокси, запущенный другим пользователем, открывает внешние соединения от своего UID и не наследует UID клиента.

Изменения подхватываются монитором за 5 секунд; немедленно применить можно через `sudo systemctl reload cryguard.service`. Ошибка нового конфига оставляет старые правила и отображается как неподтверждённое состояние.

После добавления реальных транспортных адресов VPN переключить режим можно в окне или командами `sudo cryguard mode all` и `sudo cryguard start`. Вернуться к выборочной защите: `sudo cryguard mode ai`. В `all` прямой DNS, LAN и SSH тоже закрыты; подключение клиента к серверу должно работать без внешнего DNS. Не включай этот режим из удалённой сессии без доступа к локальной консоли.

## Туннели и сетевые правила

В nftables используется **одна собственная таблица `inet cryguard`**. Цепочка `postrouting` типа `filter`, приоритет `110`, проверяет конечный выходной интерфейс после обычных изменений маршрута и SNAT. Она охватывает исходящий и пересылаемый через стек хоста IP-трафик.

Разрешены интерфейсы `meta oifkind "tun"` с `meta oiftype 65534` (`ARPHRD_NONE`); TAP, bridge и veth не принимаются за TUN. При `wireguard = true` разрешён `oifkind "wireguard"`. Правило относится ко всем таким интерфейсам и к появляющимся в будущем, независимо от имени.

Нет общего разрешения `ct state established,related`: открытый поток тоже проверяется при переходе на физический маршрут. Разрешение из чужой таблицы не отменяет наш drop; чужой запрет может помешать VPN. Замена таблицы выполняется одной транзакцией: ошибка команд nft оставляет старый набор правил.

В `all` дополнительно разрешены точные транспортные IP/порт/протокол из `endpoints` и минимальные DHCP/NDP-пакеты. Эти транспортные исключения доступны любому процессу и пересылаемому трафику. Публичный DNS и произвольная локальная сеть вне VPN не разрешаются. Программа не является входящим firewall.

В `ai` адреса получаются через **системный DNS/NSS** (`getent ahosts`), не через встроенный публичный DNS. Ответы добавляются к кэшу без удаления старых. Предел 16384 адреса: при превышении обновление отклоняется. Полнота IPv4/IPv6 зависит от NSS, ответы DoH/CDN/fake-IP могут отличаться. Поэтому `ai` не гарантирует покрытие всех запросов; для запрета неизвестных адресов нужен `all` или отдельный UID.

Любой доверенный TUN/WireGuard может вести куда угодно: шифрование, страна выходного IP и доступность VPN-сервера не проверяются. Режим прокси без TUN отдельно не поддерживается. ARP, raw Ethernet, XDP, отдельные namespace с собственным физическим выходом и привилегированный противник вне модели защиты.

## Daemon, значок и полный выход

Системные units: `cryguard.service`, `cryguard-watch.service`, `cryguard-refresh.service` / `.timer`. Службы намеренно не удаляют правила при обычном `systemctl stop` или сбое. Чтобы снять защиту, используй `cryguard off` / `cryguard stop` либо меню.

`cryguard-watch.service` работает постоянно и проверяет эталон таблицы каждые 5 секунд. Проверки сравнивают канонические правила без значений счётчиков. Если правила не изменились, они не переустанавливаются. Состояние доступно обычному пользователю через root-owned JSON-файлы. Снимок старше 15 секунд не считается подтверждением защиты.

Значок — отдельное приложение GTK3 + AppIndicator, окно — GTK4 в отдельном процессе. Они запускаются обычным пользователем; только команды изменения правил поднимаются через polkit. Резервный `polkit-gnome` запускается с приложением, не заменяет зарегистрированный агент окружения и завершается, если это собственный дочерний процесс приложения.

Пользовательская служба `cryguard-tray.service` привязана к `graphical-session.target`. XDG Autostart установлен как резервный способ. Gio.Application не допускает двух экземпляров одного значка в одной D-Bus-сессии. В bare niri можно использовать `spawn-at-startup "cryguard" "tray" "--autostart"`.

Полный выход из меню сначала сохраняет OFF и снимает правила, затем останавливает системные службы. Только после успеха он отключает user-service и записывает `$XDG_CONFIG_HOME/cryguard/tray-disabled`, чтобы XDG Autostart не вернул значок при следующем входе. Ручной `cryguard tray` сбрасывает эту отметку. При ошибке снятия правил daemon не останавливается; при отмене polkit значок остаётся и показывает ошибку.

## Загрузка и совместимость

`cryguard.service` загружает сохранённое состояние до `network-pre.target`, после local-fs и nftables. Сеть initramfs не покрывается. Одна лишь зависимость `Before=` не запрещает запуск сети при сбое службы.

Для более строгого порядка в CachyOS/NetworkManager создай drop-in через `sudo systemctl edit NetworkManager.service`:

```ini
[Unit]
Requires=cryguard.service
After=cryguard.service
```

Затем `sudo systemctl daemon-reload`. Зависимость действует при следующем запуске NetworkManager. Ошибка CryGUARD может оставить сеть выключенной; для восстановления нужна локальная консоль. Не перезапускай NetworkManager из удалённого SSH. При удалении CryGUARD нужно убрать и этот созданный вручную drop-in, чтобы не оставить NetworkManager с отсутствующей зависимостью.

Полный `nft flush ruleset` сторонней программой создаёт окно до следующей проверки. Не используй его одновременно с защитой. VPN-клиенты/другие firewall могут управлять своими правилами: проверяй сочетание на своей машине. Автоматического снятия сторонних правил нет.

## Файлы и журнал

```text
/etc/cryguard/config.toml           # конфигурация root
/var/lib/cryguard/state.json        # включение и режим
/var/lib/cryguard/addresses.json    # накопленные адреса
/run/cryguard/applied.json         # эталон для монитора
/run/cryguard/health.json          # результат последней проверки
/usr/lib/systemd/system/           # системные службы
/usr/lib/systemd/user/cryguard-tray.service
/etc/xdg/autostart/cryguard-tray.desktop
```

`journalctl -u cryguard -u cryguard-watch -u cryguard-refresh -b` — системная часть. `journalctl --user -u cryguard-tray -b` — значок. Пакет сохраняет конфиг через механизм backup pacman, кэш остаётся при удалении.

## Восстановление и удаление

Обычное отключение: `sudo cryguard off`. Полная остановка системных служб: `sudo cryguard stop`.

Если приложение не запускается, в локальной консоли останови монитор и удали только таблицу CryGuard:

```bash
sudo systemctl disable --now cryguard-watch.service cryguard-refresh.timer cryguard-refresh.service cryguard.service
sudo nft delete table inet cryguard
```

Если таблицы уже нет, последняя команда сообщит `No such file or directory`. Не используй `nft flush ruleset`: он удаляет чужие правила. После восстановления приложения выполни `sudo cryguard off`, чтобы сбросить сохранённое включение перед повторным запуском служб.

Удаление: `sudo cryguard stop && sudo pacman -Rns cryguard-linux`. Если вручную добавлял зависимость NetworkManager от CryGuard, сначала убери этот drop-in и выполни `sudo systemctl daemon-reload`. Кэш `/var/lib/cryguard` остаётся для переустановки.

## Разработка и проверка

Из `linux/`:

```bash
make test          # конфиг, ошибки, транзакции состояния, жизненный цикл служб
make integration   # nftables/TUN/маршруты + реальный процесс daemon в новой сети
make tray-test     # реальный AppIndicator/DBusMenu в отдельной D-Bus-сессии
make gui-test      # реальное GTK4-окно: переключение, ошибки и крестик
makepkg -f         # сборка пакета без установки
```

Для `make integration` нужны user namespaces, `/dev/net/tun`, dummy/TUN и IPv6. Если user namespaces запрещены: `sudo unshare --net python3 tests/integration_netns.py`. Не запускай тестовый файл напрямую в пространстве сети хоста. Он дополнительно отказывается работать, если видит интерфейсы кроме loopback.

После установки доступны `cryguard doctor` и `sudo cryguard self-test`. Второй запускает тот же сетевой набор из root-owned файлов пакета в **новом** namespace и не меняет firewall основной сети. Проверка не отключает реальный Happ.

CI в `../.github/workflows/linux.yml`: сетевые тесты на Linux runner и отдельный job на текущем Arch Linux для unit-тестов, протокола трея, сборки пакета и проверки определений systemd. Это не тест полноценной загрузки Arch в виртуальной машине и не проверка реального удалённого сервера VPN.

Модули: `core.py` — правила и конфиг; `control.py` — состояние/DNS/monitor; `services.py` — lifecycle systemd; `tray.py` — индикатор; `session.py` — пользовательский автозапуск; `doctor.py` — диагностика; `gui.py` — окно; `niri.py` — установка float-правила; `cli.py` — команды.

[MIT](LICENSE), [атрибуция оригинала](THIRD_PARTY_NOTICES.md). Исходный Windows-проект сохранён в `../windows/`; Linux-бэкенд реализован отдельно.
