<?php

namespace App\Models;

// use Illuminate\Contracts\Auth\MustVerifyEmail;
use Database\Factories\UserFactory;
use Filament\Auth\MultiFactor\App\Concerns\InteractsWithAppAuthentication;
use Filament\Auth\MultiFactor\App\Concerns\InteractsWithAppAuthenticationRecovery;
use Filament\Auth\MultiFactor\App\Contracts\HasAppAuthentication;
use Filament\Auth\MultiFactor\App\Contracts\HasAppAuthenticationRecovery;
use Filament\Facades\Filament;
use Filament\Models\Contracts\FilamentUser;
use Filament\Models\Contracts\HasTenants;
use Filament\Panel;
use Illuminate\Database\Eloquent\Builder;
use Illuminate\Database\Eloquent\Collection;
use Illuminate\Database\Eloquent\Factories\HasFactory;
use Illuminate\Database\Eloquent\Model;
use Illuminate\Database\Eloquent\Relations\HasMany;
use Illuminate\Database\Eloquent\Relations\HasOne;
use Illuminate\Foundation\Auth\User as Authenticatable;
use Illuminate\Http\Request;
use Illuminate\Notifications\Notifiable;
use Illuminate\Support\Facades\DB;
use WeakMap;

class User extends Authenticatable implements FilamentUser, HasAppAuthentication, HasAppAuthenticationRecovery, HasTenants
{
    /** @use HasFactory<UserFactory> */
    use HasFactory;

    use InteractsWithAppAuthentication;
    use InteractsWithAppAuthenticationRecovery;
    use Notifiable;

    /** @var WeakMap<Request, array<int, list<string>>>|null */
    private ?WeakMap $capabilities = null;

    /**
     * The attributes that are mass assignable.
     *
     * @var list<string>
     */
    protected $fillable = [
        'name',
        'email',
        'password',
        'is_panel_operator',
    ];

    /**
     * The attributes that should be hidden for serialization.
     *
     * @var list<string>
     */
    protected $hidden = [
        'password',
        'remember_token',
    ];

    /**
     * Get the attributes that should be cast.
     *
     * @return array<string, string>
     */
    protected function casts(): array
    {
        return [
            'email_verified_at' => 'datetime',
            'password' => 'hashed',
            'is_panel_operator' => 'boolean',
        ];
    }

    public function memberships(): HasMany
    {
        return $this->hasMany(TenantMembership::class);
    }

    public function canAccessPanel(Panel $panel): bool
    {
        return match ($panel->getId()) {
            'admin' => (bool) $this->is_panel_operator,
            'inbox' => $this->activeTenants()->exists(),
            default => false,
        };
    }

    /** @return Builder<Tenant> */
    private function activeTenants(): Builder
    {
        // The Members resource scopes TenantMembership globally. The switcher and entry
        // check need all of this user's active memberships, even inside an open tenant.
        $memberships = $this->memberships()
            ->withoutGlobalScope(Filament::getPanel('inbox')->getTenancyScopeName())
            ->where('status', 'active');

        return Tenant::query()->where('status', 'active')
            ->whereIn('id', $memberships->select('tenant_id'));
    }

    /** @return Collection<int, Tenant> */
    public function getTenants(Panel $panel): Collection
    {
        return $this->activeTenants()->orderBy('id')->get();
    }

    public function canAccessTenant(Model $tenant): bool
    {
        return $tenant instanceof Tenant && $this->activeTenants()->whereKey($tenant)->exists();
    }

    /** @return list<string> */
    public function capabilitiesIn(Tenant $tenant): array
    {
        $request = request();
        $this->capabilities ??= new WeakMap;
        $this->capabilities[$request] ??= [];

        return $this->capabilities[$request][$tenant->getKey()] ??= DB::table('tenant_member_capabilities')
            ->where('tenant_id', $tenant->getKey())
            ->where('user_id', $this->getKey())
            ->pluck('capability_key')->all();
    }

    /**
     * The moderator this account is linked to, if any (`moderators.user_id`, revision 0009). The
     * link grants nothing — admin access is `is_panel_operator` alone.
     */
    public function moderator(): HasOne
    {
        return $this->hasOne(Moderator::class);
    }
}
