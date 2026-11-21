package ru.spo.auth.hh;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;
import ru.spo.auth.mock.MockVacancyData;

import java.net.URI;
import java.net.URLEncoder;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.util.*;
import java.util.concurrent.*;

/**
 * Реальный парсер вакансий с hh.ru через поисковый JSON-шард hh.ru.
 * Собирает вакансии по направлениям (Java, React), определяет грейд по названию и требуемому опыту
 * и размечает стек технологий через полнотекстовый индекс hh.ru.
 */
@Component
public class HhVacancyScraper {

    private static final Logger log = LoggerFactory.getLogger(HhVacancyScraper.class);

    private static final String SEARCH_URL = "https://hh.ru/shards/vacancy/search";
    private static final String USER_AGENT =
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36";

    private static final String JAVA_BASE =
            "(NAME:(Java NOT JavaScript) OR (NAME:(Backend OR Бэкенд OR Разработчик OR Developer) AND Java AND Spring))";
    private static final String REACT_BASE =
            "(NAME:(React) OR (NAME:(Frontend OR Фронтенд OR \"Front-end\" OR Разработчик OR Developer) AND React AND (TypeScript OR JavaScript OR Redux OR Next)))";
    private static final String FULLSTACK_BASE =
            "(NAME:(Fullstack OR \"Full-stack\" OR \"Full stack\" OR Фуллстек OR \"Фулл-стек\" OR \"Фулл стек\"))";

    private record SkillQuery(String direction, String skillId, String query, int maxPages) {}

    private static final List<SkillQuery> QUERIES = List.of(
            // Базовые выборки по направлениям
            new SkillQuery("java", "java", JAVA_BASE, 5),
            new SkillQuery("react", "react", REACT_BASE, 5),
            new SkillQuery("fullstack", "fullstack", FULLSTACK_BASE, 5),

            // Навыки Java-направления
            new SkillQuery("java", "spring", JAVA_BASE + " AND (Spring OR \"Spring Boot\")", 4),
            new SkillQuery("java", "sql", JAVA_BASE + " AND (SQL)", 4),
            new SkillQuery("java", "postgresql", JAVA_BASE + " AND (PostgreSQL OR Postgres)", 4),
            new SkillQuery("java", "kafka", JAVA_BASE + " AND (Kafka)", 3),
            new SkillQuery("java", "docker", JAVA_BASE + " AND (Docker)", 3),
            new SkillQuery("java", "kubernetes", JAVA_BASE + " AND (Kubernetes OR k8s)", 3),
            new SkillQuery("java", "cicd", JAVA_BASE + " AND (\"CI/CD\" OR GitLab OR Jenkins OR GitHub)", 3),
            new SkillQuery("java", "testing", JAVA_BASE + " AND (JUnit OR Mockito OR Testcontainers OR Тестирование)", 3),
            new SkillQuery("java", "git", JAVA_BASE + " AND (Git)", 4),
            new SkillQuery("java", "architecture", JAVA_BASE + " AND (Микросервисы OR Microservices OR Архитектура OR Highload OR \"System Design\")", 3),

            // Навыки React-направления
            new SkillQuery("react", "javascript", REACT_BASE + " AND (JavaScript OR JS)", 4),
            new SkillQuery("react", "typescript", REACT_BASE + " AND (TypeScript OR TS)", 4),
            new SkillQuery("react", "css", REACT_BASE + " AND (CSS OR SCSS OR Tailwind OR HTML)", 4),
            new SkillQuery("react", "nextjs", REACT_BASE + " AND (\"Next.js\" OR NextJS)", 2),
            new SkillQuery("react", "redux", REACT_BASE + " AND (Redux OR RTK OR MobX OR Zustand)", 3),
            new SkillQuery("react", "testing", REACT_BASE + " AND (Jest OR Vitest OR Cypress OR Playwright OR Testing OR Тестирование)", 2),
            new SkillQuery("react", "git", REACT_BASE + " AND (Git)", 4),
            new SkillQuery("react", "docker", REACT_BASE + " AND (Docker)", 2),
            new SkillQuery("react", "kubernetes", REACT_BASE + " AND (Kubernetes OR k8s)", 2),
            new SkillQuery("react", "cicd", REACT_BASE + " AND (\"CI/CD\" OR GitLab OR GitHub)", 2),
            new SkillQuery("react", "architecture", REACT_BASE + " AND (Архитектура OR Architecture OR FSD OR Микрофронтенд OR \"System Design\")", 2),

            // Навыки Fullstack-направления: Frontend
            new SkillQuery("fullstack", "react", FULLSTACK_BASE + " AND (React OR \"React.js\")", 4),
            new SkillQuery("fullstack", "typescript", FULLSTACK_BASE + " AND (TypeScript OR TS)", 4),
            new SkillQuery("fullstack", "javascript", FULLSTACK_BASE + " AND (JavaScript OR JS)", 4),
            new SkillQuery("fullstack", "nextjs", FULLSTACK_BASE + " AND (\"Next.js\" OR NextJS)", 3),
            new SkillQuery("fullstack", "vue", FULLSTACK_BASE + " AND (Vue OR \"Vue.js\" OR VueJS OR Vue3)", 3),
            new SkillQuery("fullstack", "nuxt", FULLSTACK_BASE + " AND (Nuxt OR \"Nuxt.js\" OR NuxtJS)", 2),
            new SkillQuery("fullstack", "angular", FULLSTACK_BASE + " AND (Angular)", 3),
            new SkillQuery("fullstack", "css", FULLSTACK_BASE + " AND (CSS OR SCSS OR Tailwind OR HTML)", 4),
            new SkillQuery("fullstack", "redux", FULLSTACK_BASE + " AND (Redux OR RTK OR MobX OR Zustand OR Pinia)", 2),

            // Навыки Fullstack-направления: Backend
            new SkillQuery("fullstack", "nodejs", FULLSTACK_BASE + " AND (\"Node.js\" OR NodeJS OR Node)", 4),
            new SkillQuery("fullstack", "nestjs", FULLSTACK_BASE + " AND (NestJS OR \"Nest.js\" OR Express OR Fastify)", 3),
            new SkillQuery("fullstack", "python", FULLSTACK_BASE + " AND (Python)", 4),
            new SkillQuery("fullstack", "django", FULLSTACK_BASE + " AND (Django OR FastAPI OR Flask)", 3),
            new SkillQuery("fullstack", "java", FULLSTACK_BASE + " AND (Java NOT JavaScript)", 3),
            new SkillQuery("fullstack", "spring", FULLSTACK_BASE + " AND (Spring OR \"Spring Boot\")", 3),
            new SkillQuery("fullstack", "go", FULLSTACK_BASE + " AND (Golang OR Go)", 3),
            new SkillQuery("fullstack", "php", FULLSTACK_BASE + " AND (PHP)", 3),
            new SkillQuery("fullstack", "laravel", FULLSTACK_BASE + " AND (Laravel OR Symfony OR Yii)", 3),
            new SkillQuery("fullstack", "csharp", FULLSTACK_BASE + " AND (\"C#\" OR \".NET\" OR \"ASP.NET\")", 3),

            // Навыки Fullstack-направления: Базы данных и Инфраструктура
            new SkillQuery("fullstack", "sql", FULLSTACK_BASE + " AND (SQL)", 4),
            new SkillQuery("fullstack", "postgresql", FULLSTACK_BASE + " AND (PostgreSQL OR Postgres)", 4),
            new SkillQuery("fullstack", "mysql", FULLSTACK_BASE + " AND (MySQL OR MariaDB)", 3),
            new SkillQuery("fullstack", "mongodb", FULLSTACK_BASE + " AND (MongoDB OR Mongo)", 3),
            new SkillQuery("fullstack", "redis", FULLSTACK_BASE + " AND (Redis)", 3),
            new SkillQuery("fullstack", "graphql", FULLSTACK_BASE + " AND (GraphQL OR REST)", 3),
            new SkillQuery("fullstack", "kafka", FULLSTACK_BASE + " AND (Kafka OR RabbitMQ)", 3),
            new SkillQuery("fullstack", "docker", FULLSTACK_BASE + " AND (Docker)", 4),
            new SkillQuery("fullstack", "kubernetes", FULLSTACK_BASE + " AND (Kubernetes OR k8s)", 2),
            new SkillQuery("fullstack", "cicd", FULLSTACK_BASE + " AND (\"CI/CD\" OR GitLab OR Jenkins OR GitHub)", 3),
            new SkillQuery("fullstack", "testing", FULLSTACK_BASE + " AND (Jest OR Vitest OR Playwright OR Cypress OR Pytest OR JUnit OR Тестирование)", 3),
            new SkillQuery("fullstack", "git", FULLSTACK_BASE + " AND (Git)", 4),
            new SkillQuery("fullstack", "architecture", FULLSTACK_BASE + " AND (Микросервисы OR Microservices OR Архитектура OR Highload OR \"System Design\")", 3)
    );

    private final ObjectMapper objectMapper;
    private final HttpClient httpClient;

    public HhVacancyScraper(ObjectMapper objectMapper) {
        this.objectMapper = objectMapper;
        this.httpClient = HttpClient.newBuilder()
                .connectTimeout(Duration.ofSeconds(10))
                .followRedirects(HttpClient.Redirect.NORMAL)
                .build();
    }

    private static final class MutableVacancy {
        final String id;
        final String title;
        final String company;
        final String direction;
        final String grade;
        final Set<String> skills = ConcurrentHashMap.newKeySet();
        final String city;
        final Integer salaryFrom;
        final Integer salaryTo;
        final String url;
        final Instant publishedAt;

        MutableVacancy(String id, String title, String company, String direction, String grade,
                       String city, Integer salaryFrom, Integer salaryTo, String url, Instant publishedAt) {
            this.id = id;
            this.title = title;
            this.company = company;
            this.direction = direction;
            this.grade = grade;
            this.city = city;
            this.salaryFrom = salaryFrom;
            this.salaryTo = salaryTo;
            this.url = url;
            this.publishedAt = publishedAt;
        }
    }

    public List<MockVacancyData.Vacancy> fetchAllFromHh() {
        long startMs = System.currentTimeMillis();
        ConcurrentMap<String, MutableVacancy> collected = new ConcurrentHashMap<>();

        ExecutorService pool = Executors.newFixedThreadPool(6);
        try {
            List<Callable<Void>> tasks = QUERIES.stream()
                    .<Callable<Void>>map(sq -> () -> {
                        runSkillQuery(sq, collected);
                        return null;
                    })
                    .toList();

            List<Future<Void>> futures = pool.invokeAll(tasks, 150, TimeUnit.SECONDS);
            for (Future<Void> future : futures) {
                try {
                    future.get();
                } catch (Exception e) {
                    log.warn("Ошибка при выполнении одного из подзапросов к hh.ru: {}", e.getMessage());
                }
            }
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            log.warn("Парсинг hh.ru был прерван");
        } finally {
            pool.shutdownNow();
        }

        List<MockVacancyData.Vacancy> result = collected.values().stream()
                .map(v -> {
                    List<String> sortedSkills = new ArrayList<>(v.skills);
                    Collections.sort(sortedSkills);
                    return new MockVacancyData.Vacancy(
                            v.id,
                            v.title,
                            v.company,
                            v.direction,
                            v.grade,
                            List.copyOf(sortedSkills),
                            v.city,
                            v.salaryFrom,
                            v.salaryTo,
                            "hh.ru",
                            v.url,
                            v.publishedAt
                    );
                })
                .sorted(Comparator.comparing(MockVacancyData.Vacancy::publishedAt).reversed())
                .toList();

        log.info("Сбор с hh.ru завершён за {} мс: получено {} уникальных вакансий",
                System.currentTimeMillis() - startMs, result.size());
        return result;
    }

    private void runSkillQuery(SkillQuery sq, ConcurrentMap<String, MutableVacancy> collected) {
        for (int page = 0; page < sq.maxPages(); page++) {
            JsonNode vacanciesNode = fetchPage(sq.query(), page);
            if (vacanciesNode == null || !vacanciesNode.isArray() || vacanciesNode.isEmpty()) {
                break;
            }
            for (JsonNode item : vacanciesNode) {
                processVacancyNode(item, sq.direction(), sq.skillId(), collected);
            }
            if (vacanciesNode.size() < 100) {
                break;
            }
        }
    }

    private JsonNode fetchPage(String queryText, int page) {
        String encoded = URLEncoder.encode(queryText, StandardCharsets.UTF_8);
        String url = SEARCH_URL + "?text=" + encoded + "&items_on_page=100&page=" + page + "&order_by=publication_time";
        HttpRequest req = HttpRequest.newBuilder(URI.create(url))
                .timeout(Duration.ofSeconds(15))
                .header("User-Agent", USER_AGENT)
                .header("Accept", "application/json")
                .header("X-Requested-With", "XMLHttpRequest")
                .GET()
                .build();
        try {
            HttpResponse<String> res = httpClient.send(req, HttpResponse.BodyHandlers.ofString());
            if (res.statusCode() != 200) {
                log.warn("hh.ru ответил со статусом {} для page={}", res.statusCode(), page);
                return null;
            }
            JsonNode root = objectMapper.readTree(res.body());
            return root.path("vacancySearchResult").path("vacancies");
        } catch (Exception e) {
            log.warn("Не удалось загрузить страницу {} с hh.ru: {}", page, e.getMessage());
            return null;
        }
    }

    private void processVacancyNode(JsonNode node,
                                    String direction,
                                    String skillId,
                                    ConcurrentMap<String, MutableVacancy> collected) {
        long vacancyId = node.path("vacancyId").asLong(0);
        if (vacancyId <= 0) return;

        String key = "hh-" + direction + "-" + vacancyId;
        MutableVacancy vacancy = collected.computeIfAbsent(key, k -> parseVacancy(k, vacancyId, node, direction));
        vacancy.skills.add(direction);
        vacancy.skills.add(skillId);
        String snippet = textOrDefault(node.path("snippet").path("requirement"), "")
                + " " + textOrDefault(node.path("snippet").path("responsibility"), "");
        inferSkillsFromText(vacancy.title, snippet, direction, vacancy.skills);
    }

    private MutableVacancy parseVacancy(String id, long vacancyId, JsonNode node, String direction) {
        String title = textOrDefault(node.path("name"), "Разработчик");
        JsonNode companyNode = node.path("company");
        String company = textOrDefault(companyNode.path("visibleName"),
                textOrDefault(companyNode.path("name"), "Компания"));
        String city = textOrDefault(node.path("area").path("name"), "Не указан");

        String workExperience = textOrDefault(node.path("workExperience"), "");
        String grade = inferGrade(title, workExperience);

        JsonNode comp = node.path("compensation");
        String currency = textOrDefault(comp.path("currencyCode"), "RUR");
        Integer salaryFrom = parseSalaryToRub(comp.path("from"), currency);
        Integer salaryTo = parseSalaryToRub(comp.path("to"), currency);

        String url = textOrDefault(node.path("links").path("desktop"), "https://hh.ru/vacancy/" + vacancyId);
        Instant publishedAt = parsePublishedAt(node);

        return new MutableVacancy(id, title, company, direction, grade, city, salaryFrom, salaryTo, url, publishedAt);
    }

    static String inferGrade(String title, String workExperience) {
        String lower = title.toLowerCase(Locale.ROOT);
        if (lower.contains("lead") || lower.contains("тимлид") || lower.contains("руководител")
                || lower.contains("архитектор") || lower.contains("architect") || lower.contains("principal")
                || lower.contains("head of")) {
            return "lead";
        }
        if (lower.contains("senior") || lower.contains("сеньор") || lower.contains("синьор")
                || lower.contains("старший") || lower.contains("ведущий") || lower.contains("главный")
                || lower.contains("sr.")) {
            return "senior";
        }
        if (lower.contains("junior") || lower.contains("джун") || lower.contains("младший")
                || lower.contains("стажер") || lower.contains("стажёр") || lower.contains("intern")
                || lower.contains("trainee")) {
            return "junior";
        }
        if (lower.contains("middle") || lower.contains("мидл") || lower.contains("миддл")) {
            return "middle";
        }

        return switch (workExperience) {
            case "noExperience" -> "junior";
            case "between1And3" -> "middle";
            case "between3And6" -> "senior";
            case "moreThan6" -> "lead";
            default -> "middle";
        };
    }

    private static void inferSkillsFromText(String title, String snippet, String direction, Set<String> skills) {
        String combined = (title + " " + snippet).toLowerCase(Locale.ROOT);
        if (direction.equals("react") || direction.equals("fullstack")) {
            if (combined.contains("react")) skills.add("react");
            if (combined.contains("typescript") || containsToken(combined, "ts")) skills.add("typescript");
            if (combined.contains("javascript") || containsToken(combined, "js")) skills.add("javascript");
            if (combined.contains("next.js") || combined.contains("nextjs")) skills.add("nextjs");
            if (combined.contains("redux")) skills.add("redux");
        }
        if (direction.equals("java") || direction.equals("fullstack")) {
            if (containsToken(combined, "java")) skills.add("java");
            if (combined.contains("spring")) skills.add("spring");
            if (combined.contains("kafka")) skills.add("kafka");
            if (combined.contains("postgres")) skills.add("postgresql");
        }
        if (direction.equals("fullstack")) {
            if (containsToken(combined, "vue") || combined.contains("vue.js") || combined.contains("vuejs")) skills.add("vue");
            if (combined.contains("nuxt")) skills.add("nuxt");
            if (combined.contains("angular")) skills.add("angular");
            if (combined.contains("node.js") || combined.contains("nodejs") || containsToken(combined, "node")) skills.add("nodejs");
            if (combined.contains("nestjs") || combined.contains("nest.js") || combined.contains("express")) skills.add("nestjs");
            if (combined.contains("python")) skills.add("python");
            if (combined.contains("django") || combined.contains("fastapi") || combined.contains("flask")) skills.add("django");
            if (combined.contains("golang") || containsToken(combined, "go")) skills.add("go");
            if (containsToken(combined, "php")) skills.add("php");
            if (combined.contains("laravel") || combined.contains("symfony")) skills.add("laravel");
            if (combined.contains("c#") || combined.contains(".net") || combined.contains("asp.net")) skills.add("csharp");
            if (combined.contains("mysql") || combined.contains("mariadb")) skills.add("mysql");
            if (combined.contains("mongodb") || containsToken(combined, "mongo")) skills.add("mongodb");
            if (combined.contains("redis")) skills.add("redis");
            if (combined.contains("graphql")) skills.add("graphql");
        }
        if (combined.contains("docker")) skills.add("docker");
        if (combined.contains("k8s") || combined.contains("kubernetes")) skills.add("kubernetes");
    }

    private static boolean containsToken(String text, String token) {
        int idx = 0;
        while ((idx = text.indexOf(token, idx)) >= 0) {
            boolean leftOk = idx == 0 || !Character.isLetterOrDigit(text.charAt(idx - 1));
            int after = idx + token.length();
            boolean rightOk = after >= text.length() || !Character.isLetterOrDigit(text.charAt(after));
            if (leftOk && rightOk) return true;
            idx = after;
        }
        return false;
    }

    private static Integer parseSalaryToRub(JsonNode amountNode, String currency) {
        if (amountNode == null || amountNode.isMissingNode() || amountNode.isNull() || !amountNode.isNumber()) {
            return null;
        }
        double value = amountNode.asDouble();
        if (value <= 0) return null;
        double multiplier = switch (currency.toUpperCase(Locale.ROOT)) {
            case "RUR", "RUB" -> 1.0;
            case "USD" -> 96.0;
            case "EUR" -> 104.0;
            case "BYR", "BYN" -> 29.0;
            case "KZT" -> 0.19;
            case "UZS" -> 0.0075;
            case "GEL" -> 35.0;
            case "AMD" -> 0.25;
            case "KGS" -> 1.1;
            default -> 1.0;
        };
        return (int) Math.round(value * multiplier);
    }

    private static Instant parsePublishedAt(JsonNode node) {
        String iso = node.path("publicationTime").path("$").asText(null);
        if (iso == null || iso.isBlank()) {
            iso = node.path("creationTime").asText(null);
        }
        if (iso != null && !iso.isBlank()) {
            try {
                return OffsetDateTime.parse(iso).toInstant();
            } catch (Exception ignored) {
            }
        }
        long epochSec = node.path("publicationTime").path("@timestamp").asLong(0);
        if (epochSec > 0) {
            return Instant.ofEpochSecond(epochSec);
        }
        return Instant.now();
    }

    private static String textOrDefault(JsonNode node, String fallback) {
        if (node == null || node.isMissingNode() || node.isNull()) return fallback;
        String text = node.asText();
        return (text == null || text.isBlank()) ? fallback : text.trim();
    }
}
