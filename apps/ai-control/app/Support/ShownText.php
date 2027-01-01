<?php

namespace App\Support;

use Illuminate\Support\HtmlString;
use Illuminate\Support\Str;

/**
 * What strangers wrote, made fit to stand in a page of ours (CM-M3 FR-1614; specs/024 contracts/inbox-page.md C4, F5). It gives words, and the view
 * escapes them. Only `linked()` gives HTML, and everything in it is escaped.
 */
final class ShownText
{
    private const NAME = 60;

    /** As much of a message as a row can show. */
    private const LINE = 160;

    private const FILE = 100;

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

    /** A whole message, with its lines. A letter that turns what stands behind it could make an address look like another one. */
    public static function text(string $text): string
    {
        return preg_replace('/[\x{202A}-\x{202E}\x{2066}-\x{2069}]|(?![\n\t])\p{Cc}/u', '', str_replace(["\r\n", "\r"], "\n", $text));
    }

    /**
     * C4: the text, escaped. Only an address of the web is a link, and what ends a sentence or closes a bracket behind it is not in it.
     */
    public static function linked(string $text): HtmlString
    {
        $html = '';
        foreach (preg_split('~(https?://[^\s<>"\p{C}]+)~iu', $text, flags: PREG_SPLIT_DELIM_CAPTURE) as $place => $part) {
            $found = $place % 2 === 1 ? self::address($part) : '';
            $address = e($found);
            $html .= ($address === '' ? '' : "<a href=\"{$address}\" target=\"_blank\" rel=\"noopener noreferrer\">{$address}</a>").e(substr($part, strlen($found)));
        }

        return new HtmlString($html);
    }

    private static function address(string $found): string
    {
        do {
            $before = $found;
            $found = preg_replace('/[\p{Po}\p{Pf}](?<![\/&#%*@])$/u', '', $found);
            if (str_ends_with($found, ')') && substr_count($found, ')') > substr_count($found, '(')) {
                $found = substr($found, 0, -1);
            }
        } while ($found !== $before);

        return preg_match('~^https?://[\p{L}\p{N}]~iu', $found) === 1 ? $found : '';
    }

    /** What the customer or a colleague called a file, without the folders. */
    public static function file(string $name): string
    {
        $name = self::inOneLine(basename(str_replace('\\', '/', $name)), '\p{C}'.self::SEEN_AS_NOTHING);

        return Str::length($name) > self::FILE ? Str::substr($name, 0, self::FILE - 1).'…' : $name;
    }

    private static function inOneLine(string $text, string $without): string
    {
        // Spaces first: a tab and a new line are control characters too, and would glue two words together.
        $spaced = preg_replace('/[\s\p{Z}]+/u', ' ', $text);

        return trim(preg_replace("/[{$without}]+/u", '', $spaced));
    }
}
