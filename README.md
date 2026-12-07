<p align="center">
  <img src="docs/assets/cryguard.svg" width="460" alt="CryGuard" />
</p>
<p align="center">😢 <b>Чтобы обрыв VPN не стал сюрпризом.</b></p>
<p align="center">Arch Linux · CachyOS · EndeavourOS · Manjaro</p>

CryGuard — VPN kill switch для Arch-based Linux с systemd. Работает с **Happ и любыми TUN-интерфейсами**, а также WireGuard. Управление — через значок в трее или отдельное окно.

## Установка

Выполни обычным пользователем в терминале графической сессии, **без sudo перед командой**:

```bash
curl -fsSL https://raw.githubusercontent.com/DarolCup/CryGUARD/main/linux/install.sh | bash
```

Нужны `curl`, `sudo`, `pacman` и интернет. Скрипт запросит пароль, установит зависимости, соберёт пакет и запустит защиту со значком. VPN должен быть установлен отдельно.

## Обновление

Повтори ту же команду:

```bash
curl -fsSL https://raw.githubusercontent.com/DarolCup/CryGUARD/main/linux/install.sh | bash
```

Конфигурация и выбранный режим сохраняются; защита включается, служба значка перезапускается. Если окно уже открыто, закрой его и открой заново.

## Как работает

- **nftables** блокирует защищённый IPv4/IPv6-трафик, если он идёт вне туннеля.
- **Служба systemd** загружает правила при старте системы и проверяет их каждые 5 секунд. Закрытие окна не отключает защиту.
- **Меню значка** позволяет включить/выключить защиту, обновить адреса, открыть окно или полностью остановить программу и её автозапуск.

Доступны два режима:

| Режим | Что блокируется вне VPN |
| --- | --- |
| `ai` — по умолчанию | Известные адреса Claude, ChatGPT / Codex и Copilot. Остальной интернет работает |
| `all` | Весь исходящий IP-трафик, кроме настроенных адресов VPN-сервера и служебных исключений |

`ai` не покрывает все меняющиеся IP и домены. Для `all` сначала укажи IP, порт и протокол VPN-сервера в `/etc/cryguard/config.toml` — [инструкция](linux/README.md#конфигурация). CryGuard не проверяет страну выходного IP и доступность VPN-сервера.

## Значок и окно

- **Waybar:** добавь `"tray"` в существующий список `modules-right`. Подойдут и другие панели с AppIndicator / StatusNotifier.
- **niri:** установщик настраивает плавающее окно **820×540**. Вручную: `cryguard setup-niri` без sudo.
- **Крестик или Escape** закрывают только окно. Для полного отключения выбери в меню **«Полностью остановить и выйти»**.

## Полезные команды

```bash
cryguard status          # состояние защиты
cryguard doctor          # диагностика
sudo cryguard self-test  # сетевые тесты в изоляции
sudo cryguard start      # включить службы и защиту
sudo cryguard off        # снять защиту, оставить службу
sudo cryguard stop       # снять защиту и отключить системные службы
cryguard tray            # вернуть значок после полного выхода
cryguard gui             # открыть окно
```

Удаление: `sudo cryguard stop && sudo pacman -Rns cryguard-linux`.

[Подробная настройка, журнал и восстановление →](linux/README.md)

## Лицензия

**[MIT](LICENSE).** Форк [CryAdmin/CryGUARD](https://github.com/CryAdmin/CryGUARD) с отдельной Linux-реализацией. Авторство и лицензия оригинала сохранены; [атрибуция](linux/THIRD_PARTY_NOTICES.md). Это не официальный релиз авторов оригинала.
