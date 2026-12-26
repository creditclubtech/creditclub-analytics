# Credit.Club Analytics

Навык для анализа бизнес- и финансовых данных Credit.Club. Помогает сравнивать исторические результаты, отслеживать текущие показатели бизнеса и видеть прогноз.

Выберите своё приложение и установите плагин. После установки напишите
«Покажи выдачи Credit.Club». Подключите единственный коннектор **Credit.Club Analytics**. При первом запросе плагин покажет приглашение.

> **Войти в Credit.Club Analytics**. После входа вы сможете выбрать отчёт из каталога или задать свой вопрос по данным Credit.Club.

После входа вернитесь в тот же чат. Для работы с отчётами нужен аккаунт с доступом к домену «Сотрудники» или «Акционеры». Если доступны оба домена, укажите в чате, какой каталог открыть.

Если вы запросили режим разработки, нажмите в чате «Подтвердить доступ к режиму разработки». После подтверждения в браузере вернитесь в тот же чат.

Credit.Club сохраняет ваш адрес электронной почты, вопросы об отчётах и обращения плагина
к сервису для анализа использования отчётности.

Откройте [выпуски Credit.Club Analytics на GitHub](https://github.com/creditclubtech/creditclub-analytics/releases)
и скачайте пакет для своего приложения. Скачивание открыто для всех. Для доступа к отчётам войдите в Credit.Club Analytics.
Для установки через marketplace в Codex или Claude Code используйте адрес [репозитория Credit.Club Analytics](https://github.com/creditclubtech/creditclub-analytics).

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

Откройте новый чат и напишите «Покажи выдачи». В Codex Desktop сводка появится в чате, а графики с тезисами — справа. Ссылка «Открыть дашборд» в ответе ведёт к тому же файлу. [Документация Codex](https://developers.openai.com/codex/plugins/).

## Claude Desktop

Скачайте **Плагин для Claude Desktop** (файл `.plugin`).
Откройте **Customize → Plugins → Add → Upload plugin** и выберите файл.
Следующую версию из файла можно установить тем же способом. По запросу «Покажи выдачи» откройте панель рядом с чатом. Если боковой просмотр недоступен, откройте приложенный HTML. В нём можно переключать неделю, месяц и год на месте и раскрыть данные под графиком.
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

## Проверить подключение и сохранить первый отчёт

Если часть данных недоступна, в отчёте останутся подтверждённые показатели. В чате и на дашборде будет видно, каких данных не хватает. Технические сведения об ошибках в отчёт не попадают.

1. Скажите «Покажи выдачи». У опубликованного «Кредитования» сверьте неделю, месяц и год в чате и панели. На вкладке года видны заключённые договоры и назначения, прогноз учитывает сделки с датой до конца года. По просьбе «без графиков» сводка придёт текстом.
2. Скажите «Сохрани выдачи по каналам за текущий месяц в моих отчётах». Дождитесь подтверждения сохранения.
3. В новом чате напишите «Покажи мои отчёты». Выберите тот же домен и откройте сохранённый отчёт. Он приватный, а значения пересчитаны на момент открытия.

Чтобы дать коллеге чтение, укажите email его аккаунта в том же домене. Чтобы изменить чужой отчёт для себя, попросите «Сохрани как новый отчёт». [Команды для работы с отчётами, фильтрами, доступом и версиями](skills/creditclub-analytics/references/saved-reports.md)

Как навык рассчитывает показатели и показывает графики в каждом клиенте, описано в [рабочем процессе](skills/creditclub-analytics/SKILL.md) и [стандарте оформления](skills/creditclub-analytics/references/report-design.md).
