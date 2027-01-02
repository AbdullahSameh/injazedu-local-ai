<?php

namespace App\Services;

use App\Models\Tenant;
use App\Support\ReplyFile;
use App\Support\UploadRoom;
use Illuminate\Filesystem\FilesystemAdapter;
use Illuminate\Support\Facades\Storage;
use Illuminate\Support\Str;
use Livewire\Features\SupportFileUploads\TemporaryUploadedFile;

/**
 * The file of a reply, on its way to WhatsApp (CM-M2 FR-1537; specs/023 contracts/sending.md U1, D-CM-53). The panel can only read
 * customers' files, so it leaves this one in a folder between the two, and the service `ai-media` checks it again and takes it
 * from there. One whose reply is never written is removed after two days (receiving.md F9).
 */
final class ReplyFiles
{
    public const TOO_LARGE = 'The file is too large. Images may have 5 MB, documents 100 MB.';

    public const WRONG_KIND = 'WhatsApp does not take this kind of file.';

    /** The column holds 240 characters. */
    private const LONGEST_NAME = 200;

    public function __construct(private readonly UploadRoom $room) {}

    /** @param string $signed what Livewire's address for files answered (CM-M3, specs/024 contracts/files.md U1). Nobody can make one for another file. */
    public static function uploaded(string $signed): TemporaryUploadedFile
    {
        $path = TemporaryUploadedFile::extractPathFromSignedPath($signed);

        return $path === false ? throw self::gone() : TemporaryUploadedFile::createFromLivewire($path);
    }

    public static function gone(): ChannelRefused
    {
        return new ChannelRefused(__('The file is not here any more. Choose it again.'), 'file');
    }

    /** @return array{key: string, type: string, name: string, size: int} the key is the one that the media store will use */
    public function keep(Tenant $tenant, TemporaryUploadedFile $file): array
    {
        if (! $file->exists()) { // Tidied after two days.
            throw self::gone();
        }
        $name = self::name($file->getClientOriginalName());
        $type = ReplyFile::typeOf($name) ?? throw self::refused();
        $size = $file->getSize();
        if ($size > ReplyFile::mostBytes($type)) {
            throw new ChannelRefused(__(self::TOO_LARGE), 'file');
        }
        if (! $this->room->isLeft()) {
            throw new ChannelRefused(UploadRoom::refusal(), 'file');
        }
        $content = $file->readStream() ?? throw self::gone();
        try {
            if (! ReplyFile::isAllowed($type, $name, $size, $content)) {
                throw self::refused();
            }

            return ['key' => $this->put($tenant, $content), 'type' => $type, 'name' => $name, 'size' => $size];
        } finally {
            fclose($content);
        }
    }

    /**
     * Written under another name first, so that nobody finds half a file.
     *
     * @param  resource  $content
     */
    private function put(Tenant $tenant, $content): string
    {
        rewind($content);
        $hash = hash_init('sha256');
        hash_update_stream($hash, $content);
        $sha256 = hash_final($hash);
        rewind($content);
        $folder = (string) $tenant->getKey();
        $this->disk()->writeStream($incoming = "{$folder}/.incoming-".Str::uuid(), $content);
        $this->disk()->move($incoming, "{$folder}/{$sha256}");

        return "tenants/{$folder}/media/".substr($sha256, 0, 2)."/{$sha256}";
    }

    /** The customer reads it. Without a path and what nobody can see, and with its ending. */
    private static function name(string $typed): string
    {
        $last = Str::afterLast(str_replace('\\', '/', $typed), '/'); // `basename()` drops Arabic letters.
        $name = trim(preg_replace('/[\p{Cc}\p{Cf}]+/u', ' ', $last) ?? '');
        if (mb_strlen($name) <= self::LONGEST_NAME) {
            return $name;
        }
        $ending = '.'.mb_substr(Str::afterLast($name, '.'), 0, 10);

        return mb_substr($name, 0, self::LONGEST_NAME - mb_strlen($ending)).$ending;
    }

    private static function refused(): ChannelRefused
    {
        return new ChannelRefused(__(self::WRONG_KIND), 'file');
    }

    private function disk(): FilesystemAdapter
    {
        return Storage::disk('uploads');
    }
}
