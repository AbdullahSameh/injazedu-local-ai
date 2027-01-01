<?php

namespace App\Support;

use Illuminate\Support\Str;

/**
 * What strangers wrote, made fit to stand in a line of ours (CM-M3 FR-1614; specs/024 contracts/inbox-page.md C4, F5). It does not escape: the view does.
 */
final class ShownText
{
    private const NAME = 60;

    /** As much of a message as a row can show. */
    private const LINE = 160;

    /** Letters that are seen as nothing although they are letters or symbols, so `\p{C}` does not have them. */
    private const SEEN_AS_NOTHING = '\x{034F}\x{115F}\x{1160}\x{17B4}\x{17B5}\x{180B}-\x{180F}\x{2800}\x{3164}\x{FE00}-\x{FE0F}\x{FFA0}';

    /** Those that turn the direction of everything behind them. */
    private const TURNS = '\x{061C}\x{200E}\x{200F}\x{202A}-\x{202E}\x{2066}-\x{2069}';

    /** F5: the profile's name, otherwise the phone number, otherwise a number of ours. */
    public static function name(?string $profile, ?string $phone, int $contact): string
    {
        $name = self::inOneLine($profile ?? '', '\p{C}'.self::SEEN_AS_NOTHING);

        return match (true) {
            $name !== '' => Str::length($name) > self::NAME ? Str::substr($name, 0, self::NAME - 1).'…' : $name,
            $phone !== null => self::phone($phone),
            default => __('Customer :number', ['number' => $contact]),
        };
    }

    /** WhatsApp gives a number as digits only, with the country first. */
    public static function phone(string $digits): string
    {
        return '+'.ltrim($digits, '+');
    }

    /** The beginning of a message. Emoji that are joined stay joined. */
    public static function line(string $text): string
    {
        return Str::limit(self::inOneLine($text, self::TURNS.'\p{Cc}'), self::LINE, '…');
    }

    private static function inOneLine(string $text, string $without): string
    {
        // Spaces first: a tab and a new line are control characters too, and would glue two words together.
        $spaced = preg_replace('/[\s\p{Z}]+/u', ' ', $text);

        return trim(preg_replace("/[{$without}]+/u", '', $spaced));
    }
}
