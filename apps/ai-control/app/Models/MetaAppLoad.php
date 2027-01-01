<?php

namespace App\Models;

use App\Support\ChannelStatus;
use Illuminate\Support\Number;

/**
 * What an app has sent in the last 24 hours (CM-M2 FR-1521, specs/023 contracts/receiving.md X1). The worker counts it and the
 * panel only reads it. The limits are the worker's; `MetaAppsPagesTest` compares these two with its file.
 */
class MetaAppLoad extends ChannelRow
{
    public const MOST_DELIVERIES = 50_000;

    public const MOST_BYTES = 1024 ** 3;

    protected $table = 'meta_app_load';

    protected $primaryKey = 'app_id';

    public $incrementing = false;

    protected function casts(): array
    {
        return ['over_since' => 'datetime', 'checked_at' => 'datetime'];
    }

    /**
     * 023 R6. An old count is not shown as a fresh one, and limits nobody (X2).
     *
     * @return array{text: string, over: ?string}
     */
    public function lines(): array
    {
        if ($this->checked_at->diffInSeconds(now()) > ChannelStatus::SECRET_FRESH_S) {
            return ['text' => __('Last 24 hours').': '.__('Not checked for :duration', ['duration' => $this->checked_at->diffForHumans(syntax: true)]), 'over' => null];
        }

        return [
            'text' => __('Last 24 hours: :count of :most deliveries, :size of :limit', [
                'count' => Number::format($this->deliveries_24h), 'most' => Number::format(self::MOST_DELIVERIES),
                'size' => Number::fileSize($this->bytes_24h, 1), 'limit' => Number::fileSize(self::MOST_BYTES),
            ]),
            'over' => $this->over_since === null ? null
                : __('Over its limit since :time. What Meta sends now comes later.', ['time' => ChannelStatus::time($this->over_since)]),
        ];
    }
}
