from prometheus_client import Counter, Gauge

GYM_EVENTS_TOTAL = Counter(
    "alfitron_gym_events_total",
    "Total gym events logged",
    ["user_id"]
)

EXERCISE_PR_UPGRADES_TOTAL = Counter(
    "alfitron_pr_upgrades_total",
    "Total automatic default weight/time upgrades (PRs)",
    ["user_id", "exercise_name", "metric_type"]
)

WEEKLY_SESSIONS_COMPLETED = Gauge(
    "alfitron_weekly_sessions_completed",
    "Gym sessions completed in the current ISO week",
    ["user_id"]
)

WEEKLY_TARGET = Gauge(
    "alfitron_weekly_target",
    "Target weekly gym sessions",
    ["user_id"]
)

WEEKLY_STREAK = Gauge(
    "alfitron_weekly_streak",
    "Current consecutive weeks hitting the gym target",
    ["user_id"]
)

EXERCISE_CURRENT_DEFAULT = Gauge(
    "alfitron_exercise_default_value",
    "Current default weight (kg) or duration (seconds)",
    ["user_id", "exercise_name", "metric_type"]
)