package com.example.supportdesk;

import java.time.Duration;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.time.ZoneId;
import java.time.ZoneOffset;
import java.util.LinkedHashMap;
import java.util.Map;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

@Service
public class StatsService {

    private static final String[] STATUS_ORDER = {"open", "pending", "resolved", "closed"};
    private static final String[] PRIORITY_ORDER = {"urgent", "high", "normal", "low"};

    private final TicketRepository repo;
    private final ZoneId zone;
    private final String zoneId;

    public StatsService(TicketRepository repo, @Value("${app.timezone:UTC}") String timezone) {
        this.repo = repo;
        this.zone = ZoneId.of(timezone);
        this.zoneId = timezone;
    }

    public Map<String, Object> summary(String date) {
        LocalDate day = (date == null || date.isBlank()) ? LocalDate.now(zone) : LocalDate.parse(date);
        OffsetDateTime dayStart = day.atStartOfDay(zone).toOffsetDateTime();
        OffsetDateTime dayEnd = day.plusDays(1).atStartOfDay(zone).toOffsetDateTime();

        Map<String, Long> byStatus = zeros(STATUS_ORDER);
        byStatus.putAll(repo.countBy("status"));
        Map<String, Long> byPriority = zeros(PRIORITY_ORDER);
        byPriority.putAll(repo.countBy("priority"));

        Map<String, Object> out = new LinkedHashMap<>();
        out.put("date", day.toString());
        out.put("timezone", zoneId);
        out.put("total", repo.countAll());
        out.put("byStatus", byStatus);
        out.put("byPriority", byPriority);
        out.put("dueToday", repo.countDueBetween(dayStart.withOffsetSameInstant(ZoneOffset.UTC),
                dayEnd.withOffsetSameInstant(ZoneOffset.UTC)));
        out.put("overdue", repo.countOverdueBefore(dayEnd.withOffsetSameInstant(ZoneOffset.UTC)));
        return out;
    }

    private static Map<String, Long> zeros(String[] keys) {
        Map<String, Long> m = new LinkedHashMap<>();
        for (String k : keys) {
            m.put(k, 0L);
        }
        return m;
    }
}
