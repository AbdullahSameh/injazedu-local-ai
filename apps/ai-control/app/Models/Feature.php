<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\HasMany;

/** A platform feature and its system switch (data-model §2). The row is registered by a revision. */
class Feature extends Model
{
    protected $table = 'features';

    protected $primaryKey = 'key';

    protected $keyType = 'string';

    public $incrementing = false;

    public $timestamps = false;

    protected function casts(): array
    {
        return [
            'enabled' => 'boolean',
            'sort_order' => 'integer',
            'updated_at' => 'datetime',
        ];
    }

    public function tenantFeatures(): HasMany
    {
        return $this->hasMany(TenantFeature::class, 'feature_key');
    }

    public function capabilities(): HasMany
    {
        return $this->hasMany(Capability::class, 'feature_key');
    }
}
