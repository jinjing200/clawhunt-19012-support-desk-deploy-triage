package com.example.supportdesk;

/** API 返回的工单结构。时间统一折算为 +08:00 的 ISO-8601 字符串。 */
public record Ticket(
        long id,
        String subject,
        String customer,
        String channel,
        String priority,
        String status,
        String assignee,
        String createdAt,
        String dueAt,
        String updatedAt) {
}
