<?php

namespace App\Models;

// use Illuminate\Contracts\Auth\MustVerifyEmail;
use App\Services\SignInSecurity;
use Database\Factories\UserFactory;
use Filament\Auth\MultiFactor\App\Concerns\InteractsWithAppAuthentication;
use Filament\Auth\MultiFactor\App\Concerns\InteractsWithAppAuthenticationRecovery;
use Filament\Auth\MultiFactor\App\Contracts\HasAppAuthentication;
use Filament\Auth\MultiFactor\App\Contracts\HasAppAuthenticationRecovery;
use Filament\Auth\MultiFactor\Email\Contracts\HasEmailAuthentication;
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

class User extends Authenticatable implements FilamentUser, HasAppAuthentication, HasAppAuthenticationRecovery, HasEmailAuthentication, HasTenants
{
    /** @use HasFactory<UserFactory> */
    use HasFactory;

    use InteractsWithAppAuthentication;
    use InteractsWithAppAuthenticationRecovery;
    use Notifiable;

    /** @var WeakMap<Request, array<int, list<string>>>|null */
    private ?WeakMap $capabilities = null;

    /** @var WeakMap<Request, Collection<int, Tenant>>|null */
    private ?WeakMap $tenantList = null;

    /**
     * The attributes that are mass assignable.
     *
     * @var list<string>
     */
    protected $fillable = [
        'name',
        'email',
        'password',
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
            'is_super_admin' => 'boolean',
        ];
    }

    /**
     * The super admin mark (FR-910). It is not in `$fillable`: only `SuperAdminService` and the break-glass
     * command write it, so a form or a mass assignment can never give it.
     */
    public function isSuperAdmin(): bool
    {
        return (bool) $this->is_super_admin;
    }

    /**
     * Filament's email code needs this contract to send and check a code. Whether the code is asked for is decided by
     * `SignInSecurity` alone (N3), so this reads its answer and nothing is stored on the account.
     */
    public function hasEmailAuthentication(): bool
    {
        return in_array('email_code', app(SignInSecurity::class)->offered($this), true);
    }

    /** There is no per-account switch: the system switches and the sign-in level decide (FR-936). */
    public function toggleEmailAuthentication(bool $condition): void {}

    public function memberships(): HasMany
    {
        return $this->hasMany(TenantMembership::class);
    }

    public function canAccessPanel(Panel $panel): bool
    {
        return $panel->getId() === 'admin' && ($this->isSuperAdmin() || $this->activeTenants()->exists());
    }

    /** @return Builder<Tenant> */
    private function activeTenants(): Builder
    {
        // The Members resource scopes TenantMembership globally. The switcher and entry
        // check need all of this user's active memberships, even inside an open tenant.
        $memberships = $this->memberships()
            ->withoutGlobalScope(Filament::getPanel('admin')->getTenancyScopeName())
            ->where('status', 'active');

        return Tenant::query()->where('status', 'active')
            ->whereIn('id', $memberships->select('tenant_id'));
    }

    /** @return Collection<int, Tenant> */
    public function getTenants(Panel $panel): Collection
    {
        // The panel asks several times in one request (menu, default organisation, access): one read.
        $this->tenantList ??= new WeakMap;
        $request = request();

        return $this->tenantList[$request] ??= ($this->isSuperAdmin() ? Tenant::query() : $this->activeTenants())
            ->orderBy('id')->get();
    }

    public function canAccessTenant(Model $tenant): bool
    {
        return $tenant instanceof Tenant && ($this->isSuperAdmin() || $this->activeTenants()->whereKey($tenant)->exists());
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
     * What the account holds in the organisation right now, read again on every call. The services use this inside
     * their transaction (D-PF-73); a request's screens use `capabilitiesIn()`, which is read once.
     *
     * @return list<string>
     */
    public function capabilitiesNow(Tenant $tenant): array
    {
        return DB::table('tenant_member_capabilities')
            ->where('tenant_id', $tenant->getKey())
            ->where('user_id', $this->getKey())
            ->pluck('capability_key')->all();
    }

    /**
     * The moderator this account is linked to, if any (`moderators.user_id`, revision 0009). The
     * link grants no panel access.
     */
    public function moderator(): HasOne
    {
        return $this->hasOne(Moderator::class);
    }
}
