-- Enable patient self-registration on new and unmodified clinic installations.
-- A subsequent administrator change takes precedence on future launches.
UPDATE sys_config
SET config_value = 'true', update_by = 'qf_migration', update_time = CURRENT_TIMESTAMP
WHERE config_key = 'sys.account.registerUser'
  AND config_value = 'false' AND update_time IS NULL;
