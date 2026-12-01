<!-- ptt-lint: disable-file — файл содержит исходные тексты с нарушениями -->

# Before and after

Each example names the genre and the rules. A rewrite keeps every fact, condition, hedge and actor of the source. It adds no step, cause, actor or guarantee. Where the source is unclear about who acts, the rewrite keeps it unclear and says so.

## agent — tool description (RU)

**Before:**
> Инструмент осуществляет синхронизацию состояния между настроенными бэкендами и, в случае обнаружения конфликта, может разрешить его автоматически в зависимости от заданной стратегии либо выносит конфликт на ручное рассмотрение.

**After:**
> Инструмент синхронизирует состояние между бэкендами из конфигурации. При конфликте действие инструмента зависит от стратегии в конфигурации. Инструмент может разрешить конфликт автоматически. Иначе инструмент передаёт конфликт на ручное рассмотрение.

Rules: nominalization (8.2.3.10), participles «настроенными», «заданной» (8.2.3.11), one statement per sentence (8.2.3.14). The hedge «может» and the dependence on the strategy stay. The rewrite does not say how or when the tool reads the strategy: the source does not say it.

## agent — error message (EN)

**Before:**
> An error may have occurred while processing your request due to a possible mismatch in the expected data format, which could be caused by an outdated client version.

**After:**
> An error may have occurred while processing your request. A possible cause is a mismatch in the expected data format. An outdated client version could cause this mismatch.

Rules: sentence length, one statement per sentence. The hedges may, possible and could stay. The rewrite names no server and adds no troubleshooting step: the source has neither.

## procedure — runbook step (RU)

**Before:**
> Чтобы откатить релиз, сначала необходимо произвести остановку сервиса, затем выполнить восстановление БД из бэкапа, после чего сервис запускается заново.

**After:**
> Чтобы откатить релиз:
>
> 1. Остановите сервис.
> 2. Восстановите базу данных из резервной копии.
>
> После восстановления сервис запускается заново.
>
> Оставлено как есть: «сервис запускается заново» — исходник не говорит, кто запускает сервис: оператор или автоматика.

Rules: one command per sentence (8.2.5.2), verb instead of «произвести остановку» (8.2.3.10), plural imperative with the verb first (8.2.3.9), anglicism «бэкап» and abbreviation «БД» expanded (8.2.3.6, 8.2.3.8). The restart stays descriptive: a «Запустите сервис» step would assign the restart to the operator.

`ptt_fidelity.py` reports an obligation warning: «необходимо» became an imperative. In an УТР instruction the imperative carries the obligation, so the warning is expected.

## procedure — safety note (RU)

**Before:**
> Обратите внимание, что замену блока питания следует производить только после того, как питание было отключено и прошло не менее 30 секунд.

**After:**
> Внимание! Заменяйте блок питания только после того, как отключите питание и пройдёт не менее 30 секунд.

Rules: a warning starts with the command (8.2.7), nominalization «замену … производить» (8.2.3.10), passive «было отключено» (8.2.3.13). «Только после», both conditions and «не менее 30 секунд» stay attached to the replacement. ГОСТ 2.105 treats «следует» as an obligatory form, so the imperative keeps the strength. `ptt_fidelity.py` warns that «следует» is gone: read the warning and check this.

## docs — README (RU with English terms)

**Before:**
> LiteLLM proxy обеспечивает бесшовную интеграцию с 100+ провайдерами и позволяет осуществлять маршрутизацию запросов на лету.

**After:**
> LiteLLM proxy работает со 100+ провайдерами. LiteLLM proxy позволяет маршрутизировать запросы во время работы.

Rules: marketing word «бесшовную» deleted (8.2.3.5), nominalization «осуществлять маршрутизацию» (8.2.3.10), metaphor «на лету» (8.2.3.5). `100+` and the capability «позволяет» stay. One name for the product.

## report — status (EN)

**Before:**
> The migration has been successfully completed and all the services have been seamlessly switched over to the new cluster.

**After:**
> The migration has completed successfully. All services switched to the new cluster.

Rules: marketing word "seamlessly", phrasal verb "switched over", passive voice. Present perfect stays in the first sentence: the result is current. In the `report` genre the linter reports it as `info`.

## Kept as-is

**Before:**
> Запрос мог завершиться с ошибкой из-за несовпадения формата данных.

**After:** unchanged.

The sentence has 9 words, one statement and a hedge. Return it and say in one line that it already follows the rules.
