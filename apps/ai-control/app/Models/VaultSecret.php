<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Attributes\Scope;
use Illuminate\Database\Eloquent\Builder;
use Illuminate\Database\Eloquent\Relations\BelongsTo;
use Illuminate\Database\Eloquent\Relations\HasMany;

/**
 * That a secret was set, by whom and until when (PF-M4b FR-1414). Never its value: the sealed values have no model, and the
 * panel's login may add one and never read one.
 */
class VaultSecret extends ChannelRow
{
    protected $table = 'vault_secrets';

    protected function casts(): array
    {
        return [
            'tenant_id' => 'integer', 'expires_on' => 'date:Y-m-d', 'set_at' => 'datetime', 'valid_until' => 'datetime',
            'ended_at' => 'datetime',
        ];
    }

    public function setBy(): BelongsTo
    {
        return $this->belongsTo(User::class, 'set_by_user_id');
    }

    public function checks(): HasMany
    {
        return $this->hasMany(VaultCheck::class, 'secret_id');
    }

    /** After a lost key the same access token is entered again, and then there is no former one to revoke in Meta. */
    public function replacedAnotherToken(): bool
    {
        $before = self::query()->where('token_id', $this->token_id)->where('id', '<', $this->id)->latest('id')->first();

        return $before?->end_reason === 'replaced' && $before->fingerprint !== $this->fingerprint;
    }

    #[Scope]
    protected function current(Builder $query): void
    {
        $query->whereNull('ended_at')->whereNull('valid_until');
    }

    /** The app secret before the current one, while it still counts for receiving. */
    #[Scope]
    protected function former(Builder $query): void
    {
        $query->whereNull('ended_at')->whereRaw('valid_until > now()');
    }
}
