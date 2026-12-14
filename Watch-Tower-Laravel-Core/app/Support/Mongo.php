<?php

namespace App\Support;

use MongoDB\BSON\ObjectId;

/** Small helpers for querying collections written by the Python collector. */
final class Mongo
{
    /**
     * Values the collector may have stored as ObjectId or as string.
     * Querying with both avoids missing documents either way.
     *
     * @return array<int, mixed>
     */
    public static function idVariants(string $id): array
    {
        $variants = [$id];

        if (preg_match('/\A[0-9a-f]{24}\z/i', $id)) {
            $variants[] = new ObjectId($id);
        }

        return $variants;
    }

    /** Escape user input for use inside a Mongo regex filter. */
    public static function regexSafe(string $value): string
    {
        return preg_quote($value, '/');
    }
}
