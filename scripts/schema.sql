-- Football Live Analytics schema (db_soccer)
-- Compatible with MariaDB 10.11+

CREATE TABLE IF NOT EXISTS leagues (
  id INT AUTO_INCREMENT PRIMARY KEY,
  api_id INT NULL UNIQUE,
  name VARCHAR(120) NOT NULL,
  country VARCHAR(80) NULL,
  logo_url VARCHAR(255) NULL,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS teams (
  id INT AUTO_INCREMENT PRIMARY KEY,
  api_id INT NULL UNIQUE,
  name VARCHAR(120) NOT NULL,
  short_name VARCHAR(40) NULL,
  logo_url VARCHAR(255) NULL,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS matches (
  id INT AUTO_INCREMENT PRIMARY KEY,
  api_fixture_id INT NULL UNIQUE,
  league_id INT NULL,
  home_team_id INT NOT NULL,
  away_team_id INT NOT NULL,
  status VARCHAR(30) NOT NULL DEFAULT 'NS',
  elapsed INT NOT NULL DEFAULT 0,
  home_goals INT NOT NULL DEFAULT 0,
  away_goals INT NOT NULL DEFAULT 0,
  kickoff_at DATETIME NULL,
  is_demo TINYINT(1) NOT NULL DEFAULT 0,
  finished_at DATETIME NULL,
  archive_note VARCHAR(80) NULL,
  last_synced_at DATETIME NULL,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  CONSTRAINT fk_matches_league FOREIGN KEY (league_id) REFERENCES leagues(id) ON DELETE SET NULL,
  CONSTRAINT fk_matches_home FOREIGN KEY (home_team_id) REFERENCES teams(id),
  CONSTRAINT fk_matches_away FOREIGN KEY (away_team_id) REFERENCES teams(id),
  INDEX idx_matches_status (status),
  INDEX idx_matches_kickoff (kickoff_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Minute-by-minute cumulative snapshots for Soccer789-style charts
CREATE TABLE IF NOT EXISTS match_snapshots (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  match_id INT NOT NULL,
  minute INT NOT NULL,
  home_goals INT NOT NULL DEFAULT 0,
  away_goals INT NOT NULL DEFAULT 0,
  attacks_home INT NOT NULL DEFAULT 0,
  attacks_away INT NOT NULL DEFAULT 0,
  dang_attacks_home INT NOT NULL DEFAULT 0,
  dang_attacks_away INT NOT NULL DEFAULT 0,
  shot_on_home INT NOT NULL DEFAULT 0,
  shot_on_away INT NOT NULL DEFAULT 0,
  shot_off_home INT NOT NULL DEFAULT 0,
  shot_off_away INT NOT NULL DEFAULT 0,
  corners_home INT NOT NULL DEFAULT 0,
  corners_away INT NOT NULL DEFAULT 0,
  possession_home INT NOT NULL DEFAULT 50,
  possession_away INT NOT NULL DEFAULT 50,
  yellow_home INT NOT NULL DEFAULT 0,
  yellow_away INT NOT NULL DEFAULT 0,
  red_home INT NOT NULL DEFAULT 0,
  red_away INT NOT NULL DEFAULT 0,
  recorded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_match_minute (match_id, minute),
  CONSTRAINT fk_snap_match FOREIGN KEY (match_id) REFERENCES matches(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS match_events (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  match_id INT NOT NULL,
  minute INT NOT NULL,
  team_side ENUM('home','away') NOT NULL,
  event_type VARCHAR(40) NOT NULL,
  detail VARCHAR(120) NULL,
  player_name VARCHAR(120) NULL,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_event_match FOREIGN KEY (match_id) REFERENCES matches(id) ON DELETE CASCADE,
  INDEX idx_events_match (match_id, minute)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS sync_logs (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  source VARCHAR(40) NOT NULL,
  status VARCHAR(20) NOT NULL,
  message VARCHAR(500) NULL,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS alert_conditions (
  id INT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(120) NOT NULL,
  description VARCHAR(255) NULL,
  rules_json JSON NOT NULL,
  is_enabled TINYINT(1) NOT NULL DEFAULT 1,
  cooldown_minutes INT NOT NULL DEFAULT 10,
  notify_line TINYINT(1) NOT NULL DEFAULT 0,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS alert_hits (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  condition_id INT NOT NULL,
  match_id INT NOT NULL,
  side VARCHAR(16) NOT NULL,
  minute INT NOT NULL,
  title VARCHAR(200) NOT NULL,
  message VARCHAR(500) NOT NULL,
  metrics_json JSON NULL,
  is_read TINYINT(1) NOT NULL DEFAULT 0,
  notified_line TINYINT(1) NOT NULL DEFAULT 0,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_hit_dedupe (condition_id, match_id, side, minute),
  INDEX idx_hits_created (created_at),
  CONSTRAINT fk_hit_condition FOREIGN KEY (condition_id) REFERENCES alert_conditions(id) ON DELETE CASCADE,
  CONSTRAINT fk_hit_match FOREIGN KEY (match_id) REFERENCES matches(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS notify_settings (
  id INT PRIMARY KEY DEFAULT 1,
  line_token VARCHAR(255) NULL,
  line_enabled TINYINT(1) NOT NULL DEFAULT 0,
  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Keep legacy table for compatibility (optional feed)
CREATE TABLE IF NOT EXISTS tb_data (
  id INT(150) NOT NULL AUTO_INCREMENT,
  time_inplay VARCHAR(50) DEFAULT '0',
  home_name VARCHAR(50) DEFAULT '0',
  away_name VARCHAR(50) DEFAULT '0',
  league VARCHAR(50) DEFAULT '0',
  home_goals VARCHAR(50) DEFAULT '0',
  away_goals VARCHAR(50) DEFAULT '0',
  attacks_home VARCHAR(50) DEFAULT '0',
  attacks_away VARCHAR(50) DEFAULT '0',
  dang_attacks_home VARCHAR(50) DEFAULT '0',
  dang_attacks_away VARCHAR(50) DEFAULT '0',
  shot_on_home VARCHAR(50) DEFAULT '0',
  shot_on_away VARCHAR(50) DEFAULT '0',
  shot_off_home VARCHAR(50) DEFAULT '0',
  shot_off_away VARCHAR(50) DEFAULT '0',
  corners_home VARCHAR(50) DEFAULT '0',
  corners_away VARCHAR(50) DEFAULT '0',
  yellow_cards_home VARCHAR(50) DEFAULT '0',
  yellow_cards_away VARCHAR(50) DEFAULT '0',
  red_cards_home VARCHAR(50) DEFAULT '0',
  red_cards_away VARCHAR(50) DEFAULT '0',
  status VARCHAR(50) DEFAULT '0',
  time_start VARCHAR(50) DEFAULT '0',
  asian_handicap_inplay VARCHAR(50) DEFAULT '0',
  date VARCHAR(50) DEFAULT '0',
  time_stamp TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb3;
