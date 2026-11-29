# Credit.Club Analytics

Навык для анализа бизнес- и финансовых данных Credit.Club. Помогает сравнивать исторические результаты, отслеживать текущие показатели бизнеса и видеть прогноз.

Скажите «Сохрани выдачи по каналам за текущий месяц в моих отчётах». Отчёт будет приватным и при следующем открытии получит актуальные данные. Чтобы коллега получил доступ, укажите в чате email его аккаунта. Команда «Сохрани как новый отчёт» создаёт отдельную приватную копию.

Выберите своё приложение и установите плагин. После установки напишите
«Покажи выдачи Credit.Club». Подключите единственный коннектор **Credit.Club Analytics**. При первом запросе плагин покажет приглашение.

> **Войти через Google**. После входа вы сможете выбрать отчёт из каталога или задать свой вопрос по данным Credit.Club.

После входа вернитесь в тот же чат.

Credit.Club сохраняет ваш Google-адрес, вопросы об отчётах и обращения плагина
к сервису для анализа использования отчётности.

Откройте [выпуски Credit.Club Analytics на GitHub](https://github.com/creditclubtech/creditclub-analytics/releases)
и скачайте пакет для своего приложения. Скачивание открыто для всех. Для доступа к отчётам войдите через Google.

## Codex

В **Плагины → Управление → Marketplace → Добавить marketplace** вставьте
`https://github.com/creditclubtech/creditclub-analytics`, выберите **Credit.Club Analytics** и нажмите **Установить**.
Установка из Git-каталога поддерживает фоновые обновления.

В Codex CLI каталог и плагин можно установить командами

```sh
codex plugin marketplace add https://github.com/creditclubtech/creditclub-analytics
codex plugin add creditclub-analytics@creditclub
```

Для установки из файла скачайте **Плагин для Codex**, распакуйте ZIP в постоянную папку
и укажите полный путь к вложенной папке `creditclub-analytics` в команде:

```sh
codex plugin marketplace add "/полный/путь/creditclub-analytics"
codex plugin add creditclub-analytics@creditclub
```

Откройте новый чат и напишите «Покажи выдачи». В Codex Desktop сводка появится в чате, а графики с тезисами — справа. Ссылка «Открыть отчёт» в ответе ведёт к тому же файлу. [Документация Codex](https://developers.openai.com/codex/plugins/).

## Claude Desktop

Скачайте **Плагин для Claude Desktop** (файл `.plugin`).
Откройте **Customize → Plugins → Add → Upload plugin** и выберите файл.
Следующую версию из файла можно установить тем же способом. По запросу «Покажи выдачи» откройте приложенный HTML. В нём можно переключать неделю, месяц и год на месте и раскрыть данные под графиком.
[Инструкция Claude](https://academy.claude.com/tutorials/how-to-customize-plugins-in-cowork).

## Claude Code

Выполните `/plugin marketplace add https://github.com/creditclubtech/creditclub-analytics`, затем
`/plugin install creditclub-analytics@creditclub`.
Для фоновых обновлений включите **Auto-update** в **/plugin → Marketplaces → creditclub**.
[Документация Claude Code](https://code.claude.com/docs/en/plugins/install#keep-plugins-updated).

## Kimi Code

Скачайте **Плагин для Kimi Code**, распакуйте ZIP и в Kimi Code выполните
`/plugins install /полный/путь/creditclub-analytics`. Подтвердите **Trust and install** и откройте новый сеанс.
Для обновления установите пакет из следующего выпуска.
[Документация Kimi Code](https://www.kimi.com/code/docs/en/kimi-code-cli/customization/plugins.html).

## Kimi Work

В **Plugin Builder** отправьте доступную ему Git-ссылку на плагин и попросите
его импортировать. Затем откройте **Plugins → Personal** и нажмите **Install**.
Для обновления попросите Plugin Builder повторно загрузить плагин.
[Инструкция Kimi Work](https://www.kimi.com/en/help/plugins-and-skills/create).

«Какие есть отчёты?» покажет каталог. «Покажи выдачи» откроет сводку за эту
неделю и месяц с графиками. В полной HTML-панели также доступна вкладка за год. «Покажи выдачи без графиков» вернёт тот же отчёт текстом. Можно задать вопрос об отдельном канале или периоде.
