package com.example.supportdesk;

import java.time.OffsetDateTime;
import java.time.ZoneId;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api")
public class TicketController {

    private static final Set<String> STATUSES = Set.of("open", "pending", "resolved", "closed");
    private static final Set<String> PRIORITIES = Set.of("low", "normal", "high", "urgent");
    private static final Map<String, Set<String>> TRANSITIONS = Map.of(
            "open", Set.of("pending", "resolved"),
            "pending", Set.of("open", "resolved"),
            "resolved", Set.of("closed", "open"),
            "closed", Set.of());

    private final TicketRepository repo;
    private final JdbcTemplate jdbc;
    private final StatsService stats;
    private final int defaultSize;
    private final int maxSize;

    public TicketController(TicketRepository repo, JdbcTemplate jdbc, StatsService stats,
                            @Value("${app.page-size-default:10}") int defaultSize,
                            @Value("${app.page-size-max:50}") int maxSize) {
        this.repo = repo;
        this.jdbc = jdbc;
        this.stats = stats;
        this.defaultSize = defaultSize;
        this.maxSize = maxSize;
    }

    @GetMapping("/health")
    public Map<String, Object> health() {
        Integer one = jdbc.queryForObject("SELECT 1", Integer.class);
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("status", "UP");
        out.put("db", (one != null && one == 1) ? "UP" : "DOWN");
        out.put("tickets", repo.countAll());
        return out;
    }

    @GetMapping("/tickets")
    public Map<String, Object> list(@RequestParam(required = false) String status,
                                    @RequestParam(required = false) String priority,
                                    @RequestParam(required = false) String q,
                                    @RequestParam(defaultValue = "1") int page,
                                    @RequestParam(required = false) Integer size,
                                    @RequestParam(defaultValue = "dueAt,asc") String sort) {
        String sortField = "dueAt";
        String direction = "asc";
        String[] segments = sort.split(",", -1);
        if (segments.length >= 1 && !segments[0].isBlank()) {
            sortField = segments[0].trim();
        }
        if (segments.length >= 2 && !segments[1].isBlank()) {
            direction = segments[1].trim();
        }
        if (TicketRepository.sortColumn(sortField) == null) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "INVALID_SORT", "Unsupported sort field: " + sortField);
        }
        if (!"asc".equalsIgnoreCase(direction) && !"desc".equalsIgnoreCase(direction)) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "INVALID_SORT", "Unsupported sort direction: " + direction);
        }
        if (status != null && !status.isBlank() && !STATUSES.contains(status)) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "INVALID_STATUS", "Unsupported status filter: " + status);
        }
        if (priority != null && !priority.isBlank() && !PRIORITIES.contains(priority)) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "INVALID_PRIORITY", "Unsupported priority filter: " + priority);
        }
        int pageSize = size == null ? defaultSize : size;
        if (pageSize < 1 || pageSize > maxSize) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "INVALID_PAGE_SIZE", "size must be between 1 and " + maxSize);
        }
        if (page < 1) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "INVALID_PAGE", "page must be >= 1");
        }
        long total = repo.count(status, priority, q);
        List<Ticket> items = repo.find(status, priority, q, sortField, direction, pageSize, (page - 1) * pageSize);
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("items", items);
        out.put("total", total);
        out.put("page", page);
        out.put("size", pageSize);
        return out;
    }

    @GetMapping("/tickets/{id}")
    public Ticket get(@PathVariable long id) {
        return repo.findById(id)
                .orElseThrow(() -> new ApiException(HttpStatus.NOT_FOUND, "NOT_FOUND", "Ticket not found: " + id));
    }

    @PatchMapping("/tickets/{id}/status")
    public Ticket patchStatus(@PathVariable long id, @RequestBody Map<String, Object> body) {
        Object raw = body == null ? null : body.get("status");
        String target = raw == null ? "" : String.valueOf(raw).trim();
        if (!STATUSES.contains(target)) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "INVALID_STATUS", "Unsupported status: " + target);
        }
        Ticket current = repo.findById(id)
                .orElseThrow(() -> new ApiException(HttpStatus.NOT_FOUND, "NOT_FOUND", "Ticket not found: " + id));
        if (!TRANSITIONS.get(current.status()).contains(target)) {
            throw new ApiException(HttpStatus.CONFLICT, "INVALID_TRANSITION",
                    "Cannot move from " + current.status() + " to " + target);
        }
        repo.updateStatus(id, target, OffsetDateTime.now(ZoneId.of("UTC")));
        return repo.findById(id).orElseThrow();
    }

    @GetMapping("/stats/summary")
    public Map<String, Object> summary(@RequestParam(required = false) String date) {
        return stats.summary(date);
    }

    @GetMapping(value = "/export.csv", produces = "text/csv;charset=UTF-8")
    public ResponseEntity<String> exportCsv(@RequestParam(required = false) String status,
                                            @RequestParam(required = false) String priority) {
        if (status != null && !status.isBlank() && !STATUSES.contains(status)) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "INVALID_STATUS", "Unsupported status filter: " + status);
        }
        List<Ticket> rows = repo.find(status, priority, null, "id", "asc", maxSize, 0);
        StringBuilder sb = new StringBuilder("id,subject,customer,channel,priority,status,assignee,created_at,due_at\n");
        for (Ticket t : rows) {
            sb.append(t.id()).append(',')
              .append(csv(t.subject())).append(',')
              .append(csv(t.customer())).append(',')
              .append(t.channel()).append(',')
              .append(t.priority()).append(',')
              .append(t.status()).append(',')
              .append(csv(t.assignee() == null ? "" : t.assignee())).append(',')
              .append(t.createdAt()).append(',')
              .append(t.dueAt()).append('\n');
        }
        return ResponseEntity.ok()
                .contentType(MediaType.parseMediaType("text/csv; charset=UTF-8"))
                .body(sb.toString());
    }

    private static String csv(String v) {
        if (v == null) {
            return "";
        }
        if (v.contains(",") || v.contains("\"") || v.contains("\n")) {
            return "\"" + v.replace("\"", "\"\"") + "\"";
        }
        return v;
    }
}
