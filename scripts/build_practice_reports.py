"""Build the three practice reports with python-docx; render separately for QA."""
from pathlib import Path

from docx import Document
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "reports"
AUTHOR = "Богатырев Сергей Александрович"
REPOSITORY_URL = "https://github.com/N0manz/fullstack"


def paragraph(doc, text, style=None):
    return doc.add_paragraph(text, style)


def add_repository_link(metadata):
    if REPOSITORY_URL in metadata.text:
        return
    metadata.add_run("   ·   Репозиторий проекта ")
    relationship = metadata.part.relate_to(REPOSITORY_URL, RELATIONSHIP_TYPE.HYPERLINK, is_external=True)
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), relationship)
    run = metadata.add_run(REPOSITORY_URL)
    run.font.color.rgb = RGBColor.from_string("0563C1")
    run.underline = True
    link.append(run._r)
    metadata._p.append(link)


def heading(doc, text):
    doc.add_heading(text, level=1)


def table(doc, headers, rows):
    result = doc.add_table(rows=1, cols=len(headers))
    result.autofit = False
    result.columns[0].width = Cm(4.7)
    result.columns[1].width = Cm(12.3)
    for cell, text in zip(result.rows[0].cells, headers):
        cell.text = text
    for values in rows:
        for cell, text in zip(result.add_row().cells, values):
            cell.text = str(text)
    for index, row in enumerate(result.rows):
        for col, cell in enumerate(row.cells):
            cell.width = Cm(4.7 if col == 0 else 12.3)
            props = cell._tc.get_or_add_tcPr()
            borders = OxmlElement("w:tcBorders")
            for side in ("top", "left", "bottom", "right"):
                border = OxmlElement("w:" + side)
                for key, value in (("val", "single"), ("sz", "4"), ("color", "D9D9D9")):
                    border.set(qn("w:" + key), value)
                borders.append(border)
            props.append(borders)
            margins = OxmlElement("w:tcMar")
            for side in ("top", "left", "bottom", "right"):
                margin = OxmlElement("w:" + side)
                margin.set(qn("w:w"), "95")
                margin.set(qn("w:type"), "dxa")
                margins.append(margin)
            props.append(margins)
            shading = OxmlElement("w:shd")
            shading.set(qn("w:fill"), "25435A" if index == 0 else "F0F4F8" if index % 2 else "FFFFFF")
            props.append(shading)
            for p in cell.paragraphs:
                p.paragraph_format.space_after = Pt(2)
                for run in p.runs:
                    run.font.size = Pt(10)
                    if index == 0:
                        run.font.bold = True
                        run.font.color.rgb = RGBColor(255, 255, 255)
    repeat = OxmlElement("w:tblHeader")
    result.rows[0]._tr.get_or_add_trPr().append(repeat)
    paragraph(doc, "")


def create(number, title):
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.top_margin = section.bottom_margin = Cm(1.8)
    section.left_margin = section.right_margin = Cm(2)
    for name in ("Normal", "Title", "Subtitle", "Heading 1", "Heading 2"):
        style = doc.styles[name]
        style.font.name = "Arial"
        style.font.color.rgb = RGBColor(0, 0, 0)
    doc.styles["Normal"].font.size = Pt(10.5)
    doc.styles["Normal"].paragraph_format.space_after = Pt(6)
    doc.styles["Normal"].paragraph_format.line_spacing = 1.08
    doc.styles["Title"].font.size = Pt(21)
    doc.styles["Title"].paragraph_format.space_after = Pt(8)
    doc.styles["Subtitle"].font.size = Pt(13)
    doc.styles["Subtitle"].font.italic = False
    for root in (doc.styles.element, doc.element):
        for border in list(root.iter(qn("w:pBdr"))):
            border.getparent().remove(border)
    doc.styles["Heading 1"].font.size = Pt(12)
    doc.styles["Heading 1"].paragraph_format.space_before = Pt(10)
    doc.styles["Heading 1"].paragraph_format.space_after = Pt(5)
    paragraph(doc, f"Практическая работа {number}", "Title")
    paragraph(doc, title, "Subtitle")
    paragraph(doc, "Дисциплина: Технологии разработки приложений на базе фреймворков")
    paragraph(doc, "Институт перспективных технологий и индустриального программирования\nКафедра индустриального программирования")
    metadata = paragraph(doc, f"Студент: {AUTHOR}\nГруппа: ЭФБО-15-24\nВариант проекта: HH Radar\nДата: 21.11.2026")
    add_repository_link(metadata)
    doc.core_properties.author = AUTHOR
    doc.core_properties.title = f"ПР{number} {title}"
    return doc


def checks(doc):
    table(doc, ("Проверка", "Фактический результат"), [
        ("Django check", "Ошибок конфигурации нет"),
        ("Миграции", "Все применены; несозданных изменений моделей нет"),
        ("Автотесты", "50 тестов пройдены; pytest также выполняет 4 subtests"),
        ("flake8", "Замечаний нет"),
    ])


def course(doc, topics):
    heading(doc, "Материалы Яндекс Практикума")
    paragraph(doc, "Темы для отдельного подтверждения в личном кабинете: " + topics +
              ". Выполнение кода проекта не является отметкой о прохождении внешнего курса.")


def save(doc, name):
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / name
    doc.save(path)
    print(path)


def build():
    doc = create(9, "Модели Django связи и операции ORM")
    heading(doc, "Цель и результат")
    paragraph(doc, "Развить существующий монолит HH Radar средствами Django ORM, сохранив реальные вакансии и пользовательские сценарии. Добавлены планы откликов, профиль, миграции и запросы; исходные 752 вакансии и все связи с направлениями сохранены.")
    heading(doc, "Модели и связи")
    table(doc, ("Модель", "Основные данные и отношения"), [
        ("Vacancy", "ID hh.ru, название, компания, город, зарплата, даты, slug. ManyToMany с Direction."),
        ("Direction", "Код и название направления; обратная связь vacancies."),
        ("User и Profile", "Email, хеш пароля и права; профиль OneToOne с изображением и описанием."),
        ("Application", "Дата, заметка, статус; ForeignKey к пользователю и вакансии с PROTECT."),
        ("SyncRun", "Время, статус, счётчики и ошибка сбора; инициатор с SET_NULL."),
    ])
    paragraph(doc, "Application и Profile наследуют абстрактную TimestampedModel. Уникальное ограничение БД допускает только один активный план пользователя на вакансию.")
    doc.add_page_break()
    heading(doc, "ORM и пользовательские сценарии")
    paragraph(doc, "В реестре docs/PRACTICE_9_11.md описаны 28 разных ORM-выражений. Используются чтение и CRUD, filter/exclude, Q, поиск по нескольким полям, разрешённые сортировки, select_related/prefetch_related, F/Case/Value, values, агрегаты и группировки. Paginator выводит по 12 записей и сохраняет GET-параметры.")
    heading(doc, "Миграции и данные")
    paragraph(doc, "Созданы миграции профиля, slug и salary_span, планов и статусов. Slug существующих вакансий заполнен без смены ID. Перед миграциями сделана копия SQLite; после них сравнены все исходные поля вакансий и пары ManyToMany: различий нет. Проверка внешних ключей нарушений не обнаружила.")
    paragraph(doc, "Исходная версия этой ветки уже использовала ORM; отдельная база ПР7 с ручными SQL-представлениями не предоставлялась. Для справочника реализованы seed_reference_data и fixture directions.json; выгрузка выполняется dumpdata, загрузка — loaddata.")
    heading(doc, "Проверка")
    checks(doc)
    paragraph(doc, "Команды: python manage.py check; python manage.py showmigrations; python manage.py test; pytest -q; flake8 .")
    paragraph(doc, "Подтверждения: docs/screenshots/pr9-filter-sort.png, pr9-vacancy-detail.png. Git: исходный контрольный коммит и коммит с префиксом PR9; проверка командой git log --oneline.")
    course(doc, "отношения между таблицами, модели, абстрактные модели, миграции, Django shell и fixtures")
    heading(doc, "Вывод")
    paragraph(doc, "Прикладные данные читаются и изменяются через ORM. Модели, связи, поиск, сортировка, статистика и страницы работают на сохранённой базе реальных вакансий.")
    save(doc, "PR09_ORM_Bogatyrev.docx")

    doc = create(10, "Административная панель Django и анализ SQL")
    heading(doc, "Цель и результат")
    paragraph(doc, "Настроить управление данными HH Radar и проверить ORM-запросы. Все прикладные модели зарегистрированы в русскоязычной админке; реализованы связанные формы, пользовательские столбцы, фильтр и действия; SQL проверен в Debug Toolbar.")
    table(doc, ("Возможность", "Реализация"), [
        ("Списки", "list_display, list_display_links, list_editable, ordering, list_per_page и date_hierarchy."),
        ("Поиск и фильтры", "Связанные поля vacancy__title, vacancy__company, user__email; статусы и собственный HasPlansFilter."),
        ("Связанные объекты", "Read-only ApplicationInline в карточках вакансии и пользователя; ProfileInline; list_select_related."),
        ("Столбцы и действия", "@admin.display для счётчика планов и изображения; @admin.action для отмены и завершения активных планов."),
        ("Модели и SQL", "TextChoices, ApplicationQuerySet, GeneratedField salary_span, F/values, группировки и контекстный процессор."),
    ])
    heading(doc, "Статусы и миграция")
    paragraph(doc, "Миграция 0002_status_choices переносит is_cancelled в active/cancelled до удаления флага. Исторические строки и внешние ключи проверены MigrationExecutor. Новая модель поддерживает также completed; отменённые и выполненные планы не блокируют создание нового активного плана.")
    course(doc, "админ-зона Django, получение данных из БД, сложные условия и связанные модели")
    doc.add_page_break()
    heading(doc, "Анализ SQL запросов")
    paragraph(doc, "Debug Toolbar включается флагом DJANGO_DEBUG_TOOLBAR=true только в DEBUG и для localhost. В списке планов наблюдаются 6 SQL-запросов, включая авторизацию, профиль, агрегат, подсчёт и срез. Проекция карточек использует JOIN, F и values; отдельных запросов к вакансии на каждую строку нет.")
    image = ROOT / "docs/screenshots/pr10-debug-sql.png"
    if image.exists():
        doc.add_picture(str(image), width=Cm(16.5))
        paragraph(doc, "Рисунок 1. Реальная SQL-панель списка планов откликов.")
    heading(doc, "Проверка и вывод")
    paragraph(doc, "Django check, проверка миграций и flake8 выполнены без ошибок. Все 50 тестов пройдены. Отдельные тесты подтверждают один запрос для with_related и for_cards, корректность статусов и пересчёт salary_span после изменения границ зарплаты.")
    paragraph(doc, "Подтверждения админки: pr10-admin-index.png, pr10-admin-plans.png; группировки: pr10-grouping.png. Снимки находятся в docs/screenshots. Изменения зафиксированы коммитом PR10; команда просмотра: git log --oneline.")
    paragraph(doc, "Админка обеспечивает управление данными, а модельная проверка и ограничения БД поддерживают правила предметной области. Основной интерфейс вакансий и парсер сохранены.")
    save(doc, "PR10_Admin_Bogatyrev.docx")

    doc = create(11, "Формы Django и планы откликов")
    heading(doc, "Цель и результат")
    paragraph(doc, "Реализовать ввод, проверку и сохранение пользовательских данных через Form и ModelForm. В HH Radar добавлен личный план отклика на реальную вакансию с созданием, редактированием, отменой и завершением, а также профиль с изображением.")
    table(doc, ("Форма", "Назначение"), [
        ("VacancyFilterForm", "Поиск, направление, грейд, город, динамика, сортировка и доступность для планирования; GET."),
        ("ApplicationFilterForm", "Поиск в своих планах, дата, статус и разрешённая сортировка; GET."),
        ("ApplicationForm", "ModelForm с полями vacancy, scheduled_for, note; создание и правка через instance; POST."),
        ("ProfileForm", "ModelForm с avatar и bio; multipart/form-data и request.FILES."),
    ])
    heading(doc, "Валидация и безопасность")
    paragraph(doc, "clean_scheduled_for отклоняет прошлую дату, clean формы сравнивает дату с публикацией вакансии. Application.clean проверяет наличие другого активного плана пользователя; при редактировании исключается текущий pk. Уникальное ограничение БД и транзакция защищают от параллельных дублей.")
    paragraph(doc, "Владелец назначается сервером. Чужие записи дают 404. Отмена и завершение доступны только через POST с CSRF; история сохраняется. После отмены или завершения создание нового плана разрешено. Ошибки поля и общие ошибки показываются в форме, введённые значения сохраняются.")
    paragraph(doc, "Изображение профиля: JPEG/PNG/WebP до 2 МБ и 4000×4000, UUID-имя, MEDIA_ROOT отдельно от static. Админка использует ту же проверку изображения. Старый файл удаляется после успешной транзакции.")
    course(doc, "HTML-формы, Form и ModelForm, валидация, CSRF, редактирование и изображения")
    doc.add_page_break()
    heading(doc, "Подтверждение работы формы")
    image = ROOT / "docs/screenshots/pr11-validation-card.png"
    if image.exists():
        doc.add_picture(str(image), width=Cm(14.5))
        paragraph(doc, "Рисунок 1. Серверная ошибка даты в работающей форме; запись не сохранена.")
    heading(doc, "Результаты проверки")
    paragraph(doc, "В Chrome проверены создание, ошибка прошлой даты, ошибка дубля, редактирование, отмена, повторное создание, завершение и загрузка изображения. Горизонтального переполнения нет на ширинах 320, 390, 768, 1024 и 1440 px; ошибок JavaScript и ответов 500 не обнаружено.")
    paragraph(doc, "Пройдены все 50 автоматических тестов, check, проверка миграций и flake8. Тест GET-формы подтверждает сохранение выбранной вакансии при редактировании. Тесты проверяют CSRF, изоляцию владельца, откат ошибки БД, статусы и изображения.")
    paragraph(doc, "Остальные подтверждения: docs/screenshots/pr11-*.png. Git: итоговый коммит с префиксом PR11; git log --oneline. Временные планы и аккаунт браузерной проверки удалены после проверки.")
    heading(doc, "Вывод")
    paragraph(doc, "Формы интегрированы в существующие шаблоны и ORM. Пользователь управляет собственными планами, ошибки обрабатываются на сервере; фильтры, сортировка, пагинация и реальный парсер продолжают работать.")
    save(doc, "PR11_Forms_Bogatyrev.docx")


if __name__ == "__main__":
    build()
