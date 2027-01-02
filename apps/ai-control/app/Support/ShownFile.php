<?php

namespace App\Support;

use Illuminate\Http\Request;
use Illuminate\Support\Facades\Storage;
use Illuminate\Support\Str;
use Symfony\Component\HttpFoundation\BinaryFileResponse;
use Symfony\Component\HttpFoundation\HeaderUtils;

/**
 * A file of the media store, on its way to somebody of the team (CM-M3 FR-1633, FR-1634; specs/024 contracts/files.md V, R). It comes from a stranger,
 * and nobody has looked into it before (F181). So its first bytes alone say what it is. What a browser could run is not on the list, and is only ever
 * downloaded, without a type.
 */
final readonly class ShownFile
{
    public const PICTURE = 'picture';

    public const SOUND = 'sound';

    public const FILM = 'film';

    /** V1: how a page shows a type, and the endings that belong to it, the usual one first. */
    private const KINDS = [
        'image/jpeg' => [self::PICTURE, ['jpg', 'jpeg']],
        'image/png' => [self::PICTURE, ['png']],
        'image/webp' => [self::PICTURE, ['webp']],
        'audio/ogg' => [self::SOUND, ['ogg', 'oga', 'opus']],
        'audio/mpeg' => [self::SOUND, ['mp3']],
        'audio/aac' => [self::SOUND, ['aac']],
        'audio/mp4' => [self::SOUND, ['m4a']],
        'video/mp4' => [self::FILM, ['mp4', 'm4v']],
    ];

    /** The form of MP4 is used for pictures of iPhones and for QuickTime too, so it has to say which one it is. */
    private const MP4 = [
        'audio/mp4' => ['M4A ', 'M4B '],
        'video/mp4' => ['isom', 'iso2', 'iso4', 'iso5', 'iso6', 'mp41', 'mp42', 'avc1', 'M4V ', 'MSNV'],
    ];

    /** As much of a file as is read to know it. */
    private const BEGINNING = 512;

    private const LONGEST_NAME = 100;

    private function __construct(private string $path) {}

    /**
     * Null if it is not there. The key must have the form of Python's `media_key()` for this organisation, so a wrong key in a row cannot open another
     * organisation's file (021 K1).
     */
    public static function at(int $tenant, ?string $key): ?self
    {
        $isOurs = preg_match("~\\Atenants/{$tenant}/media/([0-9a-f]{2})/\\1[0-9a-f]{62}\\z~", (string) $key) === 1;

        return $isOurs && Storage::disk('media')->fileExists($key) ? new self(Storage::disk('media')->path($key)) : null;
    }

    /** V2: how the page shows a file, by the type that was announced. Null: only as a download. If the announcement was wrong, the browser shows nothing. */
    public static function formOf(?string $announced): ?string
    {
        // WhatsApp writes a voice message's type as `audio/ogg; codecs=opus`.
        return self::KINDS[strtolower(trim(Str::before((string) $announced, ';')))][0] ?? null;
    }

    /**
     * R3…R6.
     *
     * @param  string|null  $called  what the customer or a colleague called it
     * @param  string  $ours  its name if that is none
     * @param  bool  $isWhole  M5: a part is not answered
     */
    public function response(Request $request, ?string $called, string $ours, bool $isWhole = false): BinaryFileResponse
    {
        $begins = (string) file_get_contents($this->path, length: self::BEGINNING);
        $name = self::name($called, $begins, $ours);
        if ($isWhole) {
            $request->headers->remove('Range');
        }

        return new BinaryFileResponse($this->path, headers: [
            'Content-Type' => self::typeOf($begins) ?? 'application/octet-stream',
            'Content-Disposition' => HeaderUtils::makeDisposition('attachment', $name, $ours.'.'.Str::afterLast($name, '.')),
            'X-Content-Type-Options' => 'nosniff',
            'Content-Security-Policy' => "sandbox; default-src 'none'",
            'Cache-Control' => 'private, no-store',
            'Accept-Ranges' => $isWhole ? 'none' : 'bytes',
        ], public: false, autoLastModified: false);
    }

    /** R4: what it was called, cleaned, and always with an ending that belongs to what it is. */
    public static function name(?string $called, string $begins, string $ours): string
    {
        $name = trim(ShownText::file($called ?? ''), '. ');
        $endings = self::endings($called ?? '', $begins);

        return match (true) {
            $name === '' || $endings === [] => $ours.'.'.($endings[0] ?? 'bin'),
            in_array(self::ending($name), $endings, true) => $name,
            default => Str::substr($name, 0, self::LONGEST_NAME - 1 - strlen($endings[0])).'.'.$endings[0],
        };
    }

    private static function typeOf(string $begins): ?string
    {
        return match (true) {
            str_starts_with($begins, "\xFF\xD8\xFF") => 'image/jpeg',
            str_starts_with($begins, "\x89PNG\r\n\x1A\n") => 'image/png',
            str_starts_with($begins, 'RIFF') && substr($begins, 8, 4) === 'WEBP' => 'image/webp',
            str_starts_with($begins, 'OggS') => 'audio/ogg',
            substr($begins, 4, 4) === 'ftyp' => array_find_key(self::MP4, fn (array $brands): bool => in_array(substr($begins, 8, 4), $brands, true)),
            // Without a title it begins with its first piece of sound: eleven bits that are set, the version, and the layer (III; for AAC it is 0).
            str_starts_with($begins, 'ID3'), preg_match('/\A\xFF[\xE2\xE3\xF2\xF3\xFA\xFB]/', $begins) === 1 => 'audio/mpeg',
            preg_match('/\A\xFF[\xF0\xF1\xF8\xF9]/', $begins) === 1 => 'audio/aac',
            default => null,
        };
    }

    /**
     * Documents are never shown, but they keep their ending, if they begin as such a file does. Those of an office programme all begin alike, so their own
     * ending is needed to tell them apart.
     *
     * @return list<string>
     */
    private static function endings(string $called, string $begins): array
    {
        $type = self::typeOf($begins);
        if ($type !== null) {
            return self::KINDS[$type][1];
        }
        $ending = self::ending($called);
        foreach (ReplyFile::KINDS as [$endings, $sign]) {
            if (in_array($ending, $endings, true) && ($sign === null ? ! str_contains($begins, "\0") : str_starts_with($begins, $sign))) {
                return [$ending];
            }
        }

        return str_starts_with($begins, '%PDF-') ? ['pdf'] : [];
    }

    private static function ending(string $name): string
    {
        return strtolower(Str::afterLast($name, '.'));
    }
}
