<?php

namespace App\Models;

use Illuminate\Database\Eloquent\Model;

/** The one row of system-wide sign-in settings (data-model §9). */
class PlatformSecuritySettings extends Model
{
    protected $table = 'platform_security_settings';

    public $timestamps = false;

    protected function casts(): array
    {
        return [
            'app_enabled' => 'boolean',
            'email_code_enabled' => 'boolean',
            'super_admin_min_level' => 'integer',
            'mail_confirmed_at' => 'datetime',
            'updated_at' => 'datetime',
        ];
    }

    public static function current(): self
    {
        return self::query()->findOrFail(1);
    }
}
