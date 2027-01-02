<?php

namespace App\Support;

/**
 * Which files a reply may have (CM-M2 FR-1537; specs/023 contracts/sending.md U3, D-CM-65). All limits are Meta's. A file is what its
 * first bytes say, and its ending must say the same. The service that uploads it asks again
 * (`app/domain/communication/files.py`), and `tests/fixtures/meta/reply_files.json` holds both to the same answers.
 */
final class ReplyFile
{
    private const MB = 1024 * 1024;

    private const ZIP = "PK\x03\x04";

    private const OLE = "\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1";

    private const OFFICE = 'application/vnd.openxmlformats-officedocument';

    /** Type => its endings and its first bytes. Plain text has none, and is told by all of it. */
    public const KINDS = [
        'image/jpeg' => [['jpg', 'jpeg'], "\xff\xd8\xff"],
        'image/png' => [['png'], "\x89PNG\r\n\x1a\n"],
        'application/pdf' => [['pdf'], '%PDF-'],
        self::OFFICE.'.wordprocessingml.document' => [['docx'], self::ZIP],
        self::OFFICE.'.spreadsheetml.sheet' => [['xlsx'], self::ZIP],
        self::OFFICE.'.presentationml.presentation' => [['pptx'], self::ZIP],
        'application/msword' => [['doc'], self::OLE],
        'application/vnd.ms-excel' => [['xls'], self::OLE],
        'application/vnd.ms-powerpoint' => [['ppt'], self::OLE],
        'text/plain' => [['txt'], null],
    ];

    /** The type that a file of this name must have, if a reply may have such a file at all. */
    public static function typeOf(?string $name): ?string
    {
        $ending = self::ending($name);

        return array_find_key(self::KINDS, fn (array $kind): bool => in_array($ending, $kind[0], true));
    }

    /** @return array<string, array{string, int}> by the ending: how it is shown, and the most bytes. The browser says so before it uploads (specs/024 contracts/files.md U3). */
    public static function forBrowser(): array
    {
        $files = [];
        foreach (self::KINDS as $type => [$endings]) {
            $files += array_fill_keys($endings, [self::shownAs($type), self::mostBytes($type)]);
        }

        return $files;
    }

    /** How WhatsApp shows it: "image" or "document". */
    public static function shownAs(string $type): string
    {
        return str_starts_with($type, 'image/') ? 'image' : 'document';
    }

    public static function mostBytes(string $type): int
    {
        return (self::shownAs($type) === 'image' ? 5 : 100) * self::MB;
    }

    /**
     * An empty file is none: Meta refuses it too.
     *
     * @param  resource  $content  read from where it stands, and only as far as needed
     */
    public static function isAllowed(?string $type, ?string $name, int $size, $content): bool
    {
        $kind = self::KINDS[$type] ?? null;
        if ($kind === null || $size <= 0 || $size > self::mostBytes($type) || ! in_array(self::ending($name), $kind[0], true)) {
            return false;
        }

        return $kind[1] === null ? self::isText($content) : stream_get_contents($content, strlen($kind[1])) === $kind[1];
    }

    private static function ending(?string $name): ?string
    {
        $dot = strrpos((string) $name, '.');

        return $dot === false ? null : strtolower(substr($name, $dot + 1));
    }

    /** @param resource $content UTF-8 without a zero byte; a letter can stand on both sides of a piece's end */
    private static function isText($content): bool
    {
        $rest = '';
        while (($piece = stream_get_contents($content, self::MB)) !== false && $piece !== '') {
            $piece = $rest.$piece;
            $rest = self::unfinished($piece);
            if (str_contains($piece, "\0") || ! mb_check_encoding(substr($piece, 0, strlen($piece) - strlen($rest)), 'UTF-8')) {
                return false;
            }
        }

        return $rest === '';
    }

    /** The first bytes of a letter whose others have not come yet. */
    private static function unfinished(string $piece): string
    {
        preg_match('/(?:[\xC2-\xDF]|[\xE0-\xEF][\x80-\xBF]?|[\xF0-\xF4][\x80-\xBF]{0,2})\z/', $piece, $found);

        return $found[0] ?? '';
    }
}
