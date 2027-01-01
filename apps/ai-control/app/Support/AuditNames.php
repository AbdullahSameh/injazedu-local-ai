<?php

namespace App\Support;

use App\Models\AuditEvent;
use App\Models\Capability;
use App\Models\ChannelNumber;
use App\Models\Feature;
use App\Models\InboxLabel;
use App\Models\MetaApp;
use App\Models\Tenant;
use App\Models\TenantMembership;
use App\Models\TenantRole;
use App\Models\User;
use App\Models\WhatsappAccount;

/**
 * The names behind the ids of one page of audit events, each kind read once (PF-M3.2, D-PF-91; contracts/audit-history.md
 * W and S2). Names are today's, and each is isolated, so an Arabic name inside an English sentence, and the reverse, keeps
 * the sentence's order.
 *
 * For an organisation's own history, a person is named only when they have a membership row there, active or ended. Anyone
 * else is "Platform", in every place a name can stand (W2, W3), and another organisation's role is only its number.
 */
final class AuditNames
{
    /** What stands for an id that the event does not carry (S3), and for nobody (W1). */
    private const NOBODY = '—';

    /** @var array<int, string> */
    private array $people;

    /** @var array<int, string> */
    private array $roles;

    /** @var array<int, string> */
    private array $organisations;

    /** @var array<int, string> */
    private array $apps;

    /** @var array<int, string> */
    private array $accounts;

    /** @var array<int, string> */
    private array $numbers;

    /** @var array<int, string> */
    private array $labels;

    /** @var array<string, string>|null */
    private ?array $permissions = null;

    /** @var array<string, string>|null */
    private ?array $features = null;

    /** @param iterable<AuditEvent> $events */
    public function __construct(iterable $events, private readonly ?Tenant $organisation = null)
    {
        $people = $roles = $organisations = $apps = $accounts = $numbers = $labels = [];
        foreach ($events as $event) {
            $people[] = $event->actor_user_id;
            $people[] = $event->subject_type === 'user' ? $event->subject_id : null;
            $roles[] = $event->subject_type === 'role' ? $event->subject_id : null;
            $organisations[] = $event->tenant_id;
            foreach (['user_id', 'from_user_id', 'to_user_id'] as $key) {
                $people[] = self::id($event, $key);
            }
            foreach (['role_id', 'from_role_id', 'to_role_id'] as $key) {
                $roles[] = self::id($event, $key);
            }
            // PF-M4b (022 contracts/channels-panel.md H).
            $apps[] = self::appId($event);
            $accounts[] = self::accountId($event);
            $numbers[] = self::numberId($event);
            $labels[] = self::labelId($event); // CM-M3 (024 contracts/inbox-page.md H3)
        }
        $this->apps = $this->namesOfApps(self::ids($apps));
        $this->accounts = $this->namesOfChannelRows(WhatsappAccount::class, 'name', self::ids($accounts));
        $this->numbers = $this->namesOfChannelRows(ChannelNumber::class, 'display_name', self::ids($numbers));
        $this->labels = $this->namesOfChannelRows(InboxLabel::class, 'name', self::ids($labels));
        $this->people = $this->namesOfPeople(self::ids($people));
        $this->roles = $this->namesOfRoles(self::ids($roles));
        $this->organisations = $organisation
            ? [$organisation->getKey() => $organisation->name]
            : (self::ids($organisations) ? Tenant::query()->whereKey(self::ids($organisations))->pluck('name', 'id')->all() : []);
    }

    /** An id in the event's metadata, or null. Nothing else of the metadata is ever shown. */
    public static function id(AuditEvent $event, string $key): ?int
    {
        $id = $event->metadata[$key] ?? null;

        return is_int($id) && $id > 0 ? $id : null;
    }

    /** W1, W2. */
    public function who(AuditEvent $event): string
    {
        if ($this->organisation) {
            return $this->person($event->actor_user_id) === self::NOBODY ? __('Platform') : $this->person($event->actor_user_id);
        }
        if ($event->actor_user_id !== null) {
            return $this->person($event->actor_user_id);
        }

        return $event->actor_kind === 'user' ? self::NOBODY : __('Server command');
    }

    public function person(?int $id): string
    {
        return self::shown($this->people, $id, $this->organisation ? __('Platform') : null);
    }

    public function role(?int $id): string
    {
        return self::shown($this->roles, $id);
    }

    public function organisation(?int $id): string
    {
        return self::shown($this->organisations, $id);
    }

    /** PF-M4b: today's name of the Meta app an event is about. */
    public function app(AuditEvent $event): string
    {
        return self::shown($this->apps, self::appId($event));
    }

    public function account(AuditEvent $event): string
    {
        return self::shown($this->accounts, self::accountId($event));
    }

    public function number(AuditEvent $event): string
    {
        return self::shown($this->numbers, self::numberId($event));
    }

    public function label(AuditEvent $event): string
    {
        return self::shown($this->labels, self::labelId($event));
    }

    private static function appId(AuditEvent $event): ?int
    {
        return $event->subject_type === 'meta_app' ? $event->subject_id : self::id($event, 'app_id');
    }

    private static function accountId(AuditEvent $event): ?int
    {
        return $event->subject_type === 'whatsapp_account' ? $event->subject_id : self::id($event, 'account_id');
    }

    private static function numberId(AuditEvent $event): ?int
    {
        return $event->subject_type === 'channel_number' ? $event->subject_id : null;
    }

    private static function labelId(AuditEvent $event): ?int
    {
        return $event->subject_type === 'label' ? $event->subject_id : null;
    }

    public function permission(string $key): string
    {
        $this->permissions ??= Capability::query()->pluck('label', 'key')->all();

        return isset($this->permissions[$key]) ? __($this->permissions[$key]) : $key;
    }

    public function feature(?string $key): string
    {
        $this->features ??= Feature::query()->pluck('label', 'key')->all();

        return isset($this->features[$key]) ? __($this->features[$key]) : ($key ?? self::NOBODY);
    }

    /** @param array<int, string> $names */
    private static function shown(array $names, ?int $id, ?string $missing = null): string
    {
        return match (true) {
            $id === null => self::NOBODY,
            isset($names[$id]) => self::isolated($names[$id]),
            default => $missing ?? "#{$id}",
        };
    }

    public static function isolated(string $name): string
    {
        return "\u{2068}{$name}\u{2069}";
    }

    /**
     * @param  list<int|null>  $ids
     * @return list<int>
     */
    private static function ids(array $ids): array
    {
        return array_values(array_unique(array_filter($ids)));
    }

    /**
     * @param  list<int>  $ids
     * @return array<int, string>
     */
    private function namesOfPeople(array $ids): array
    {
        if ($ids === []) {
            return [];
        }

        return User::query()->whereKey($ids)
            ->when($this->organisation, fn ($query) => $query->whereIn('id', self::membersOf($this->organisation)))
            ->pluck('name', 'id')->all();
    }

    /**
     * @param  list<int>  $ids
     * @return array<int, string>
     */
    private function namesOfRoles(array $ids): array
    {
        if ($ids === []) {
            return [];
        }

        // Filament scopes tenant models to the open organisation, and these events may be any organisation's (F44).
        return TenantRole::query()->withoutGlobalScopes()->whereKey($ids)
            ->when($this->organisation, fn ($query) => $query->where('tenant_id', $this->organisation->getKey()))
            ->get()->mapWithKeys(fn (TenantRole $role): array => [$role->getKey() => $role->label()])->all();
    }

    /**
     * An organisation reads the names of its own apps and of the platform's apps it was given (022 H5).
     *
     * @param  list<int>  $ids
     * @return array<int, string>
     */
    private function namesOfApps(array $ids): array
    {
        return $ids === [] ? [] : MetaApp::query()->whereKey($ids)
            ->when($this->organisation, fn ($query) => $query->whereHas('access',
                fn ($query) => $query->where('tenant_id', $this->organisation->getKey())))
            ->pluck('name', 'id')->all();
    }

    /**
     * @param  class-string<\App\Models\ChannelRow>  $model
     * @param  list<int>  $ids
     * @return array<int, string>
     */
    private function namesOfChannelRows(string $model, string $column, array $ids): array
    {
        return $ids === [] ? [] : $model::query()->whereKey($ids)
            ->when($this->organisation, fn ($query) => $query->where('tenant_id', $this->organisation->getKey()))
            ->pluck($column, 'id')->all();
    }

    /** The people with a membership row in the organisation, active or ended, as a subquery of ids. */
    public static function membersOf(Tenant $organisation): \Illuminate\Database\Eloquent\Builder
    {
        return TenantMembership::query()->withoutGlobalScopes()->where('tenant_id', $organisation->getKey())->select('user_id');
    }
}
