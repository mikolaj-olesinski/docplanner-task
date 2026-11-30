-- Failed log-ins in a row and the time until which the account refuses log-ins (see AccountService).
ALTER TABLE users
    ADD COLUMN failed_logins TINYINT UNSIGNED NOT NULL DEFAULT 0,
    ADD COLUMN locked_until TIMESTAMP(3) NULL;
