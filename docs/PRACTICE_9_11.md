# Реализация ПР9 ПР10 и ПР11 в HH Radar

Работы выполнены на существующем Django-монолите с реальным парсером hh.ru.
В примерах методичек используются Room и Booking; в HH Radar им соответствуют
Vacancy и Application. Application — личный план отклика, а не отправка отклика на hh.ru.
Разные пользователи могут планировать отклик на одну вакансию независимо друг от друга.

Автор: Богатырев Сергей Александрович. Группа: ЭФБО-15-24.

```mermaid
erDiagram
    User ||--o| Profile : "профиль"
    User ||--o{ Application : "личные планы"
    Vacancy ||--o{ Application : "планы на вакансию"
    Vacancy }o--o{ Direction : "направления"
    User o|--o{ SyncRun : "инициатор сбора"
```

## ПР9 Модели связи и миграции

| Пункты чек-листа | Реализация и проверка |
| --- | --- |
| 1–5 Существующий проект и модели | `Vacancy`, `Direction`, `User`, `SyncRun` сохранены; добавлены `Application` и `Profile`. Имена полей, обязательность, значения по умолчанию и первичные ключи описаны в моделях. |
| 6–7 Связи | Vacancy–Direction: ManyToMany; Application–Vacancy и Application–User: ForeignKey с PROTECT; Profile–User: OneToOne с CASCADE; SyncRun–User: SET_NULL. У связей есть related_name. |
| 8–10 Миграции и обратные связи | `accounts/0002_profile`, `vacancies/0002_vacancy_slug_salary_span`, `applications/0001_initial`, `0002_status_choices`. Проверяются обратные менеджеры `user.applications`, `vacancy.applications`, `direction.vacancies`. |
| 11–19 Чтение CRUD фильтрация поиск | Список и карточка вакансии, планы откликов, фильтры пользователя/даты/статуса/связанных полей, исключение активных планов, текстовый поиск. CRUD справочников и тестовых объектов доступен в админке и ORM. Пользователь отменяет план сменой статуса. |
| 20–22 Сортировка связи проекции | Разрешённые словари сортировки; `select_related` в карточках планов; `prefetch_related` в вакансиях; `annotate(F(...)).values(...)` в списке планов. |
| 23–24 Агрегаты и группировки | Count и Q для динамики и статусов; Direction с Count, включая пустые направления; зарплаты сгруппированы по валюте через Avg/Min/Max/Sum; компании с активными планами — GROUP BY и HAVING. |
| 25–28 Шаблоны пагинация ошибки | Paginator по 12 записей, фильтры и сортировка сохраняются в ссылках; контекст передаётся в templates; некорректные поля выводят ошибки, отсутствующие и чужие планы дают 404. |
| 29–31 Проверки документация Git | Django check, проверка миграций, 50 тестов, pytest и flake8; реестр запросов ниже; контрольные коммиты PR9, PR10, PR11. |

### Сохранение данных

Перед миграциями создан снимок SQLite. После миграций сравнены все исходные поля
752 вакансий и все пары связей Vacancy–Direction: данные совпали; `foreign_key_check`
не выявил нарушений. Slug заполнен для существующих вакансий миграцией данных.
Исходные таблицы не очищались, сгенерированные вакансии в рабочую БД не добавлялись.

В этой ветке исходная рабочая версия уже использовала Django ORM. Отдельной базы
ПР7 с ручным слоем sqlite3 не предоставлено, поэтому её импорт не изображается как
выполненная операция. Работа со старым состоянием схемы проверена тестом миграции.

### Реестр используемых ORM выражений

Это отдельные выражения с назначением в приложении, а не подсчёт вызовов методов
в одной цепочке. Составной поисковый запрос считается одним выражением.

| № | Выражение и место | Назначение |
| --- | --- | --- |
| 1 | `Vacancy.objects.all()` — `vacancies/views.py` | Базовый список вакансий. |
| 2 | `get_object_or_404(..., slug=slug)` — `vacancy_detail` | Подробная страница и 404. |
| 3 | `filter(Q(title__icontains=...) \| Q(company__icontains=...) \| Q(skills__icontains=...))` — `services/search.py` | Поиск вакансий по нескольким полям. |
| 4 | `filter(directions__slug=...)` — там же | Фильтрация по связанной модели. |
| 5 | `filter(grade=...)` — там же | Фильтрация по грейду. |
| 6 | `filter(city__icontains=...)` — там же | Поиск по строковому полю города. |
| 7 | `exclude(pk__in=active_ids)` — там же | Вакансии без активного плана текущего пользователя. |
| 8 | `order_by('-published_at', 'external_id')` — VACANCY_SORTS | Новые публикации; стабильный порядок по двум полям. |
| 9 | `order_by('company', 'title', 'external_id')` — VACANCY_SORTS | Альтернативный порядок списка. |
| 10 | `Application.objects.for_user(user)` — список планов | Изоляция записей владельца. |
| 11 | `active()` — ApplicationQuerySet | Только активные планы. |
| 12 | `cancelled()` — ApplicationQuerySet | История отменённых планов. |
| 13 | `completed()` — ApplicationQuerySet | История выполненных планов. |
| 14 | `for_date(date)` — ApplicationQuerySet | Фильтрация по выбранной дате. |
| 15 | `filter(Q(vacancy__title__icontains=...) \| Q(vacancy__company__icontains=...) \| Q(note__icontains=...))` — `applications/views.py` | Поиск планов по своей и связанной таблице. |
| 16 | `select_related('user', 'vacancy')` — `with_related()` | Карточка плана без N+1. |
| 17 | `annotate(vacancy_title=F(...), company_name=F(...)).values(...)` — `for_cards()` | Лёгкая проекция списка с JOIN. |
| 18 | `aggregate(Count(..., filter=Q(...)), Min(...), Max(...))` — `statistics()` | Счётчики статусов и диапазон дат. |
| 19 | `conflicts.exclude(pk=self.pk).exists()` — `Application.clean()` | Проверка дублей при редактировании. |
| 20 | `prefetch_related('directions')` — список/карточка вакансии | ManyToMany без запросов на каждую карточку. |
| 21 | `aggregate(current=Count(...), previous=Count(...))` — `services/trends.py` | Два завершённых периода публикаций. |
| 22 | `Direction.objects.annotate(total=Count('vacancies', distinct=True))` — `services/statistics.py` | Группировка, сохраняющая направления без вакансий. |
| 23 | `exclude(...).values('salary_currency').annotate(Avg(...), Min(...), Max(...), Sum(...))` — там же | Зарплатная сводка отдельно по валютам. |
| 24 | `active().values('vacancy__company').annotate(total=Count('pk')).filter(total__gt=0)[:10]` — там же | Группы с HAVING и ограничением. |
| 25 | `values_list('external_id', 'skills')` — `services/sync.py` | Получение только нужных полей перед upsert. |
| 26 | `update_or_create(external_id=..., defaults=...)` — там же | Повторяемое обновление реальных вакансий. |
| 27 | `get_or_create(slug=..., defaults=...)` — seed_reference_data | Идемпотентное наполнение справочника. |
| 28 | `active().update(status=..., updated_at=...)` — переходы плана | Изменение статуса без удаления истории. |

Минимумы ПР9 выполнены: чтение — ≥2, фильтры — ≥4, поиск — ≥2,
сортировка — ≥2, связи — ≥2, агрегаты/аннотации — ≥2, пагинация — 1.

### Fixtures и Django shell

```bash
python manage.py seed_reference_data
python manage.py dumpdata vacancies.Direction --indent 2 > directions-export.json
# Проверять импорт удобнее в отдельной учебной базе:
python manage.py loaddata directions
python manage.py shell
```

```python
from vacancies.models import Direction
item = Direction.objects.create(slug='practice-test', name='Учебная запись')
item.name = 'Переименована'
item.save(update_fields=['name'])
Direction.objects.get(pk=item.pk)
item.delete()  # Удаляем только созданную учебную запись.
```

## ПР10 Админка и анализ SQL

| Пункт | Реализация |
| --- | --- |
| 1 | Все прикладные модели зарегистрированы; поиск по связанной вакансии/пользователю, фильтры и сортировка. |
| 2–3 | Миграции применены; переход `is_cancelled` → `status` выполнен двумя этапами и проверен MigrationExecutor на исторических строках. В исходной рабочей БД таблицы планов ещё не было. |
| 4–6 | ApplicationQuerySet с active/cancelled/completed/for_date/for_user; ORM, сортировка и пагинация используются представлениями. |
| 7 | Аналог доступности — фильтр «Без моего активного плана». Чужие, отменённые и выполненные планы не блокируют вакансию для пользователя. |
| 8 | Сводка и список планов считают active/cancelled/completed раздельно. |
| 9 | `Vacancy.slug`, `get_absolute_url()`, маршрут `vacancies/<slug:slug>/`. |
| 10 | Контекстный процессор `core.context_processors.navigation` передаёт изображение профиля в общий шаблон. |
| 11 | `GeneratedField salary_span`: разница границ зарплаты, NULL при неизвестной границе. Значение вычисляет БД, после save требуется refresh_from_db. |
| 12 | Debug Toolbar включается только в DEBUG по отдельному флагу. Сохранён реальный снимок SQL-панели. |
| 13–17 | Shell-сценарий, check, тесты, README и Git. |

Дополнительно настроены `list_display_links`, `list_editable`, `list_per_page`,
`prepopulated_fields`, `@admin.display`, `@admin.action`, `SimpleListFilter`,
read-only inline-планы в карточках пользователя и вакансии, профиль с изображением.
Изменение статуса в админке проходит модельную проверку; bulk actions переводят
только активные планы в отменённые или выполненные.

### SQL и N+1

```bash
python -m pip install -r requirements-dev.txt
DJANGO_DEBUG_TOOLBAR=true python manage.py runserver
```

Панель доступна с localhost и по умолчанию свёрнута. Откройте «Мои отклики» и SQL.
Ожидаются запросы сессии/пользователя, профиля, агрегата, подсчёта страниц и текущего
среза. Запрос карточек содержит JOIN и aliases из F; отдельного SELECT к вакансии
для каждой строки нет. В тесте `for_cards()` весь результат читается одним запросом,
а `with_related()` получает пользователя и вакансию за один запрос.

SQLite не поддерживает ALTER ADD для STORED generated columns. Миграция salary_span
использует пересоздание таблицы через schema editor Django 5.2 на SQLite; остальные
СУБД используют стандартный AddField. Данные и ManyToMany-связи проверены после
применения. PostgreSQL в этой сессии отдельно не запускался.

## ПР11 Формы и правила предметной области

| Пункты | Реализация |
| --- | --- |
| 1–4 | VacancyFilterForm и ApplicationFilterForm: GET, типизированные значения, ошибки поля вместо traceback. |
| 5–7 | ApplicationForm — ModelForm с явными полями; подписи, widgets, help_text; GET и POST; save(commit=False). |
| 8–9 | clean_scheduled_for проверяет дату; clean формы проверяет дату относительно публикации; clean модели исключает дубли активных планов. |
| 10 | Общие ошибки и ошибки поля отображаются отдельно; введённые значения сохраняются в связанной форме. |
| 11–12 | Редактирование через instance; текущая запись исключена из проверки конфликта через exclude(pk=...). |
| 13–14 | cancel() меняет статус, не удаляет запись. После отмены можно создать новый план. |
| 15–16 | get_object_or_404 с ограничением владельца; создание, правка, отмена и завершение защищены CSRF; GET не меняет статус. |
| 17 | ProfileForm: ImageField, request.FILES, multipart/form-data, MEDIA_ROOT/MEDIA_URL; JPEG/PNG/WebP до 2 МБ и 4000×4000; UUID-имена. |
| 18–20 | Документация, 50 тестов, реальный браузер и Git. |

ProfileForm и админка используют одну проверку изображений. Пользователь не может
назначить владельца плана или привилегии через подстановку полей POST. Запись другого
владельца скрывается ответом 404. При конфликте БД транзакция откатывается, форма
показывает понятную ошибку. Исходная функциональность парсера и динамики сохранена.

## Проверки и подтверждения

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py showmigrations
python manage.py test
pytest -q
flake8 .
git log --oneline --all
```

Автоматические проверки: 50 тестов и 4 subtests в pytest; ошибок check, миграций и
flake8 нет. Изображения проверяются во временном MEDIA_ROOT, сеть hh.ru в тестах
не используется. Скриншоты реальных браузерных сценариев находятся в `docs/screenshots/pr*.png`.
Временный аккаунт браузерной проверки и его планы удаляются после проверки.

## Материалы внешнего курса

Пункты личного кабинета Яндекс Практикума проверяются отдельно самим студентом.
Кодовые примеры и тесты в этом репозитории не выдаются за подтверждение прохождения
внешнего курса. В отчётах перечислены изучаемые темы без ложных отметок о прохождении.
