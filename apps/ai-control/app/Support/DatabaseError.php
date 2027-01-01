<?php

namespace App\Support;

use Illuminate\Support\Facades\Log;
use PDOException;
use Throwable;

/**
 * What may be known of an error of the database (CM-M3 FR-1648, D-CM-118; specs/024 contracts/working-together.md S3). Its own text holds
 * what somebody typed: Laravel adds the values to the question, and Postgres the whole row that it refused. So only the name of our rule
 * is ever taken out of it, and the log gets that, the kind of error and the place.
 */
final class DatabaseError
{
    /** The word of a `RAISE EXCEPTION` of ours, or the name of a constraint. Both stand alone in the first line. */
    public static function ruleOf(PDOException $e): ?string
    {
        $line = strtok((string) ($e->errorInfo[2] ?? ''), "\n");

        return preg_match('/\AERROR:  (?:(?:new row|duplicate key|insert or update) .* violates [a-z ]+ constraint "([a-z0-9_]+)"|([a-z_]+))\z/', (string) $line, $found) === 1
            ? ($found[1] ?: $found[2]) : null;
    }

    /** Every exception that nobody caught comes by here. False: it has been written down, and Laravel writes nothing. */
    public static function report(Throwable $e): ?bool
    {
        for ($cause = $e; $cause !== null; $cause = $cause->getPrevious()) {
            if ($cause instanceof PDOException) {
                Log::error('The database refused or failed.', [
                    'sqlstate' => (string) $cause->getCode(), 'rule' => self::ruleOf($cause), 'kind' => $e::class, 'at' => self::placeOf($cause),
                ]);

                return false;
            }
        }

        return null;
    }

    /** Where our own code asked, as file and line. */
    private static function placeOf(Throwable $e): ?string
    {
        $ours = array_find($e->getTrace(), fn (array $step): bool => str_starts_with($step['file'] ?? '', app_path()));

        return $ours === null ? null : substr($ours['file'], strlen(base_path()) + 1).':'.$ours['line'];
    }
}
