<?php

namespace App\Support;

/**
 * Port of core/recon/scheduler.py::compute_next_run — computes the next
 * fire time for a schedule document. Kept behaviourally identical so
 * Laravel-created schedules and Python-claimed schedules never disagree.
 */
final class ScheduleCalculator
{
    private const FIELD_SPECS = [[0, 59], [0, 23], [1, 31], [1, 12], [0, 6]];

    public static function computeNextRun(array $schedule, ?\DateTimeImmutable $after = null): ?\DateTimeImmutable
    {
        $after = $after ?? new \DateTimeImmutable('now', new \DateTimeZone('UTC'));
        $tzName = (string) ($schedule['timezone'] ?? 'UTC');
        try {
            $tz = new \DateTimeZone($tzName);
        } catch (\Throwable) {
            $tzName = 'UTC';
            $tz = new \DateTimeZone('UTC');
        }
        $localAfter = $after->setTimezone($tz);
        $type = $schedule['schedule_type'] ?? null;

        if ($type === 'hourly') {
            $minute = (int) ($schedule['minute'] ?? 0);
            $candidate = $localAfter->setTime((int) $localAfter->format('H'), $minute, 0);
            if ($candidate <= $localAfter) {
                $candidate = $candidate->modify('+1 hour');
            }
            $localNext = $candidate;
        } elseif ($type === 'daily') {
            $localNext = self::dailyNext($localAfter, (int) ($schedule['hour'] ?? 6),
                (int) ($schedule['minute'] ?? 0), null);
        } elseif ($type === 'weekly') {
            $localNext = self::dailyNext($localAfter, (int) ($schedule['hour'] ?? 6),
                (int) ($schedule['minute'] ?? 0), (int) ($schedule['day_of_week'] ?? 0));
        } elseif ($type === 'cron') {
            try {
                $fields = self::parseCron((string) ($schedule['cron'] ?? ''));
            } catch (\InvalidArgumentException) {
                return null;
            }
            $localNext = self::cronNext($fields, $localAfter);
        } else {
            return null;
        }

        return $localNext?->setTimezone(new \DateTimeZone('UTC'));
    }

    public static function validateCron(string $expression): ?string
    {
        try {
            self::parseCron($expression);

            return null;
        } catch (\InvalidArgumentException $e) {
            return $e->getMessage();
        }
    }

    private static function dailyNext(
        \DateTimeImmutable $afterLocal, int $hour, int $minute, ?int $weekday
    ): ?\DateTimeImmutable {
        $cursor = $afterLocal->setTime($hour, $minute, 0);
        for ($i = 0; $i < 370; $i++) {
            $pythonWeekday = ((int) $cursor->format('N')) - 1; // Mon=0 .. Sun=6
            if (($weekday === null || $pythonWeekday === $weekday) && $cursor > $afterLocal) {
                return $cursor;
            }
            $cursor = $cursor->modify('+1 day');
        }

        return null;
    }

    /** @return array<int, array<int, bool>> parsed 5-field cron sets */
    private static function parseCron(string $expression): array
    {
        $parts = preg_split('/\s+/', trim($expression));
        if (count($parts) !== 5) {
            throw new \InvalidArgumentException('cron requires exactly 5 fields (minute hour day month weekday)');
        }
        $sets = [];
        foreach ($parts as $index => $field) {
            [$lo, $hi] = self::FIELD_SPECS[$index];
            $sets[] = self::parseField($field, $lo, $hi);
        }

        return $sets;
    }

    /** @return array<int, bool> indicator of allowed values lo..hi */
    private static function parseField(string $field, int $lo, int $hi): array
    {
        $allowed = array_fill($lo, $hi - $lo + 1, false);
        foreach (explode(',', $field) as $part) {
            $part = trim($part);
            if ($part === '') {
                throw new \InvalidArgumentException('empty cron list element');
            }
            $step = 1;
            if (str_contains($part, '/')) {
                [$part, $stepText] = explode('/', $part, 2);
                if (! ctype_digit($stepText) || (int) $stepText < 1) {
                    throw new \InvalidArgumentException("invalid cron step '{$stepText}'");
                }
                $step = (int) $stepText;
            }
            if ($part === '*' || $part === '') {
                $start = $lo;
                $end = $hi;
            } elseif (str_contains($part, '-')) {
                [$left, $right] = explode('-', $part, 2);
                if (! ctype_digit($left) || ! ctype_digit($right)) {
                    throw new \InvalidArgumentException("invalid cron range '{$part}'");
                }
                $start = (int) $left;
                $end = (int) $right;
            } else {
                if (! ctype_digit($part)) {
                    throw new \InvalidArgumentException("invalid cron value '{$part}'");
                }
                $start = $end = (int) $part;
            }
            if ($start < $lo || $end > $hi || $start > $end) {
                throw new \InvalidArgumentException("cron value '{$part}' out of bounds [{$lo},{$hi}]");
            }
            for ($value = $start; $value <= $end; $value += $step) {
                $allowed[$value] = true;
            }
        }

        return $allowed;
    }

    private static function allowedList(array $set): array
    {
        $values = [];
        foreach ($set as $value => $allowed) {
            if ($allowed) {
                $values[] = (int) $value;
            }
        }
        sort($values);

        return $values;
    }

    /** cron weekday (0/7 = Sunday) -> python weekday (Mon=0 .. Sun=6) */
    private static function cronWeekdays(array $weekdaySet): array
    {
        $mapped = [];
        foreach (array_keys(array_filter($weekdaySet)) as $value) {
            $mapped[] = ($value === 0 || $value === 7) ? 6 : $value - 1;
        }

        return array_unique($mapped);
    }

    private static function cronNext(array $fields, \DateTimeImmutable $localAfter): ?\DateTimeImmutable
    {
        [$minutes, $hours, $days, $months, $weekdays] = $fields;
        $allowedMinutes = self::allowedList($minutes);
        $allowedHours = self::allowedList($hours);
        $allowedDays = self::allowedList($days);
        $allowedMonths = self::allowedList($months);
        $allowedWeekdays = self::cronWeekdays($weekdays);

        $start = $localAfter->setTime((int) $localAfter->format('H'),
            (int) $localAfter->format('i'), 0)->modify('+1 minute');
        $cursor = $start->setTime((int) $start->format('H'), (int) $start->format('i'), 0);

        for ($i = 0; $i < 366 * 6 * 24; $i++) {
            $month = (int) $cursor->format('n');
            if (! in_array($month, $allowedMonths, true)) {
                // first day of next month, midnight
                $cursor = $cursor->modify('first day of next month')->setTime(0, 0, 0);
                continue;
            }
            $pythonWeekday = ((int) $cursor->format('N')) - 1;
            if (! in_array((int) $cursor->format('j'), $allowedDays, true)
                || ! in_array($pythonWeekday, $allowedWeekdays, true)) {
                $cursor = $cursor->modify('+1 day')->setTime(0, 0, 0);
                continue;
            }
            foreach ($allowedHours as $hour) {
                if ($hour < (int) $cursor->format('H')) {
                    continue;
                }
                foreach ($allowedMinutes as $minute) {
                    if ($hour === (int) $cursor->format('H') && $minute < (int) $cursor->format('i')) {
                        continue;
                    }

                    return $cursor->setTime($hour, $minute, 0);
                }
            }
            $cursor = $cursor->modify('+1 day')->setTime(0, 0, 0);
        }

        return null;
    }
}
