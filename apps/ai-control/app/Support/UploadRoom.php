<?php

namespace App\Support;

use Illuminate\Support\Facades\Storage;

/**
 * Whether the disk still takes the file of a reply (CM-M2, specs/023 contracts/sending.md U1). It is the database's disk too, so files
 * stop long before it is full, at the same limits as the files that customers send (`app/infrastructure/media_store.py`).
 */
final readonly class UploadRoom
{
    public function __construct(private float $leastBytes = 5 * 1024 ** 3, private float $leastShare = 0.10) {}

    public function isLeft(): bool
    {
        $folder = Storage::disk('uploads')->path('');
        $free = @disk_free_space($folder);
        $all = @disk_total_space($folder);

        // A disk that does not say how full it is refuses nothing here: `ai-media` asks again.
        return $free === false || $all === false || $free >= $this->leastBytes && $free >= $all * $this->leastShare;
    }

    public static function refusal(): string
    {
        return __('There is no room for files at the moment. Tell the operator.');
    }
}
