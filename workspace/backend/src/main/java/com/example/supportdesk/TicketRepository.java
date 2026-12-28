package com.example.supportdesk;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.OffsetDateTime;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

@Repository
public class TicketRepository {

    /** 展示时区：接口里的时间一律折算到 +08:00。 */
    public static final ZoneId DISPLAY_ZONE = ZoneId.of("Asia/Shanghai");

    private static final DateTimeFormatter ISO = DateTimeFormatter.ISO_OFFSET_DATE_TIME;

    private static final Map<String, String> SORT_COLUMNS = Map.of(
            "id", "id",
            "dueAt", "due_at",
            "createdAt", "created_at",
            "priority", "CASE priority WHEN 'low' THEN 1 WHEN 'normal' THEN 2 WHEN 'high' THEN 3 WHEN 'urgent' THEN 4 ELSE 0 END");

    private final JdbcTemplate jdbc;

    public TicketRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    public static String sortColumn(String field) {
        return SORT_COLUMNS.get(field);
    }

    public List<Ticket> find(String status, String priority, String q, String sortField, String direction,
                             int size, int offset) {
        List<Object> args = new ArrayList<>();
        String where = where(status, priority, q, args);
        String column = SORT_COLUMNS.getOrDefault(sortField, "id");
        String dir = "desc".equalsIgnoreCase(direction) ? "DESC" : "ASC";
        String sql = "SELECT * FROM tickets" + where + " ORDER BY " + column + " " + dir + ", id ASC LIMIT ? OFFSET ?";
        args.add(size);
        args.add(offset);
        return jdbc.query(sql, (rs, n) -> map(rs), args.toArray());
    }

    public long count(String status, String priority, String q) {
        List<Object> args = new ArrayList<>();
        String where = where(status, priority, q, args);
        Long n = jdbc.queryForObject("SELECT COUNT(*) FROM tickets" + where, Long.class, args.toArray());
        return n == null ? 0L : n;
    }

    public long countAll() {
        Long n = jdbc.queryForObject("SELECT COUNT(*) FROM tickets", Long.class);
        return n == null ? 0L : n;
    }

    public Optional<Ticket> findById(long id) {
        List<Ticket> rows = jdbc.query("SELECT * FROM tickets WHERE id = ?", (rs, n) -> map(rs), id);
        return rows.isEmpty() ? Optional.empty() : Optional.of(rows.get(0));
    }

    public int updateStatus(long id, String status, OffsetDateTime updatedAt) {
        return jdbc.update("UPDATE tickets SET status = ?, updated_at = ? WHERE id = ?",
                status, updatedAt, id);
    }

    public Map<String, Long> countBy(String column) {
        Map<String, Long> out = new java.util.LinkedHashMap<>();
        jdbc.query("SELECT " + column + " AS k, COUNT(*) AS c FROM tickets GROUP BY " + column,
                rs -> {
                    out.put(rs.getString("k"), rs.getLong("c"));
                });
        return out;
    }

    public long countDueBetween(OffsetDateTime from, OffsetDateTime to) {
        Long n = jdbc.queryForObject(
                "SELECT COUNT(*) FROM tickets WHERE due_at >= ? AND due_at < ?",
                Long.class, from, to);
        return n == null ? 0L : n;
    }

    public long countOverdueBefore(OffsetDateTime before) {
        Long n = jdbc.queryForObject(
                "SELECT COUNT(*) FROM tickets WHERE due_at < ? AND status IN ('open','pending')",
                Long.class, before);
        return n == null ? 0L : n;
    }

    private String where(String status, String priority, String q, List<Object> args) {
        List<String> parts = new ArrayList<>();
        if (status != null && !status.isBlank()) {
            parts.add("status = ?");
            args.add(status);
        }
        if (priority != null && !priority.isBlank()) {
            parts.add("priority = ?");
            args.add(priority);
        }
        if (q != null && !q.isBlank()) {
            parts.add("(LOWER(subject) LIKE ? OR LOWER(customer) LIKE ?)");
            String like = "%" + q.toLowerCase(Locale.ROOT) + "%";
            args.add(like);
            args.add(like);
        }
        return parts.isEmpty() ? "" : " WHERE " + String.join(" AND ", parts);
    }

    private Ticket map(ResultSet rs) throws SQLException {
        return new Ticket(
                rs.getLong("id"),
                rs.getString("subject"),
                rs.getString("customer"),
                rs.getString("channel"),
                rs.getString("priority"),
                rs.getString("status"),
                rs.getString("assignee"),
                fmt(rs.getObject("created_at", OffsetDateTime.class)),
                fmt(rs.getObject("due_at", OffsetDateTime.class)),
                fmt(rs.getObject("updated_at", OffsetDateTime.class)));
    }

    private static String fmt(OffsetDateTime t) {
        return t == null ? null : t.atZoneSameInstant(DISPLAY_ZONE).toOffsetDateTime().format(ISO);
    }
}
