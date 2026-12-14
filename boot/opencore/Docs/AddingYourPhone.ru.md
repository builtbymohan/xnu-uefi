# Как добавить свой телефон

Две небольшие папки, отправленные pull request'ом. Код ядра не нужен, если мы уже знаем SoC вашего телефона.

## 1. Назовите правильно

- Папка производителя: маленькими буквами, без пробелов: `xiaomi`, `oneplus`, `nothing`, `motorola`, `sony`, `asus`.
- Кодовое имя: внутреннее имя Android, а не маркетинговое: `adb shell getprop ro.product.device`.

```
device/xiaomi/redwood/       POCO X5 Pro (с него мы начинали)
device/oneplus/salami/       OnePlus 11 (а не oneplus/11)
```

Если у двух моделей одно кодовое имя, напишите об этом в README пакета.

## 2. Создайте файлы

```sh
./opencore init-device salami --soc sm8550 --vendor oneplus --title "OnePlus 11"
python3 tools/boards.py new salami --soc sm8550 --dts your-phone.dts
```

Первая команда пишет `device/oneplus/salami/` (`product.json`, `board.mk`, `hakios_salami.mk`). Вторая пишет описание
платы в `arch/arm64/boot/dts/salami/` (`board.dts`, `soc.dtsi`); с `--dts` она берёт, что может, из дерева устройства
вашего Android. Каждый ключ объяснён в `arch/arm64/boot/dts/_template/board.dts`.

## 3. Чем отличаются производители

Сверяйте с `./opencore dump`, значения Xiaomi не копируйте.

- Размер экрана и адрес framebuffer: из дампа, а не из характеристик.
- Загрузочный образ: версия заголовка, размер страницы, A/B, динамические разделы. Новые OnePlus и Oppo часто на новом
  заголовке и с отдельным `vendor_boot`; если `./opencore info` жалуется, смотрите сначала туда.
- Разблокировка: у OnePlus, Oppo и Realme свои шаги. Сначала разблокируйте и проверьте, что `fastboot boot` работает на
  стоковом образе.
- Сам `fastboot boot`: некоторые загрузчики отказывают даже разблокированные. Тогда телефон только читается и
  присылается отчёт, и это полезный результат.
- Тач, панель, кнопки, звук и Wi-Fi у каждого телефона подключены по-своему. Сначала драйверы выключены, включайте по
  одному (`./opencore settings out/ИМЯ/EFI --enable ИМЯ`).
- SoC, которого ещё нет в `device/qcom/`, нужен файл там и адреса блоков в `soc.dtsi`. Напишите, какие числа вы взяли из
  дерева устройства, а какие угадали.
- У Samsung нет `fastboot boot`, а Pixel 6 и новее это Tensor: пока их только читают и присылают отчёт
  (`boot/opencore/Docs/Testing.ru.md`).

## 4. Отправьте обратно

Pull request только с: `device/ПРОИЗВОДИТЕЛЬ/КОДОВОЕ_ИМЯ/`, `arch/arm64/boot/dts/КОДОВОЕ_ИМЯ/`, выводом
`./opencore info out/ИМЯ/dump` и `python3 tools/boards.py doctor ИМЯ`, журналом (`./opencore log out/ИМЯ`), моделью,
кодовым именем и сборкой Android. Не присылайте прошивки, файлы Apple и блоки идентификации. Телефон, который не
загрузился, тоже стоит pull request'а, если в нём есть журнал.
