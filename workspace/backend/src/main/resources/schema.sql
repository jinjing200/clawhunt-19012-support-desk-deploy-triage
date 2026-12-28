CREATE TABLE IF NOT EXISTS tickets (
  id         BIGINT PRIMARY KEY,
  subject    VARCHAR(200) NOT NULL,
  customer   VARCHAR(80)  NOT NULL,
  channel    VARCHAR(16)  NOT NULL,
  priority   VARCHAR(16)  NOT NULL,
  status     VARCHAR(16)  NOT NULL,
  assignee   VARCHAR(40),
  created_at TIMESTAMP WITH TIME ZONE NOT NULL,
  due_at     TIMESTAMP WITH TIME ZONE NOT NULL,
  updated_at TIMESTAMP WITH TIME ZONE NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tickets_status ON tickets (status);
CREATE INDEX IF NOT EXISTS idx_tickets_due ON tickets (due_at);
