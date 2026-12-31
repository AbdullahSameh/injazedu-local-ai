<?php

namespace App\Models;

use App\Support\TemplateValues;

/**
 * One version of a message template, as Meta lists it (CM-M2 FR-1547, D-CM-33). The worker writes it and the panel only reads it. A
 * sent message keeps the version that its author saw.
 */
class MessageTemplate extends ChannelRow
{
    /** Meta's word for one that can be sent. */
    private const APPROVED = 'APPROVED';

    protected $table = 'message_templates';

    protected function casts(): array
    {
        return ['components' => 'array', 'synced_at' => 'datetime', 'created_at' => 'datetime', 'replaced_at' => 'datetime'];
    }

    public function title(): string
    {
        return "{$this->name} · {$this->language}";
    }

    public function stateColor(): string
    {
        return ['APPROVED' => 'success', 'DELETED' => 'gray'][$this->status] ?? 'warning';
    }

    public function values(): ?TemplateValues
    {
        return TemplateValues::of($this->components);
    }

    /** P3, R4: marketing is what Meta calls so, and everything else is service. */
    public function purpose(): string
    {
        return $this->category === 'marketing' ? 'marketing' : 'service';
    }

    /** P2, P3: the rules would let it leave, once it has its values. */
    public function canBeSent(): bool
    {
        return $this->status === self::APPROVED && $this->replaced_at === null
            && in_array($this->category, ['marketing', 'utility', 'free_service'], true) && $this->values() !== null;
    }

    /** Its text, with the names of the values where they will stand. */
    public function text(): string
    {
        $parts = array_filter((array) $this->components, fn (mixed $part): bool => is_array($part) && is_string($part['text'] ?? null));

        return implode("\n\n", array_column($parts, 'text'));
    }
}
