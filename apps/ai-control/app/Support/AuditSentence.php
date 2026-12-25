<?php

namespace App\Support;

use App\Models\AuditEvent;
use App\Services\SignInSecurity;
use Closure;

/**
 * What each audit action says (PF-M3.2, D-PF-90; contracts/audit-history.md S). One definition per action gives its group,
 * which the Kind filter reads, and its sentence. `AuditSentenceTest` compares them with `Audit::actions()` both ways, so a
 * new action without a sentence fails the build.
 *
 * A sentence takes the keys it knows and looks each id up. It never prints metadata, and an action without a definition is
 * shown as its key alone (S4). Every key may be missing (S3).
 */
final class AuditSentence
{
    public const GROUPS = [
        'sign_in' => 'Sign-in',
        'accounts' => 'Accounts',
        'organisations' => 'Organisations',
        'roles' => 'Roles',
        'members' => 'Members',
        'features' => 'Features',
        'security' => 'Sign-in security',
        'labelling' => 'Labelling',
    ];

    /** The groups an organisation's own history can hold (F5). The others are never an organisation's events (G2). */
    public const ORGANISATION_GROUPS = ['organisations', 'roles', 'members', 'features', 'security', 'labelling'];

    public static function of(AuditEvent $event, AuditNames $names): string
    {
        $definition = self::definitions()[$event->action] ?? null;

        return $definition === null ? $event->action : $definition[1]($event, $names);
    }

    /** S5: the permissions a role gained and lost, or null. */
    public static function details(AuditEvent $event, AuditNames $names): ?string
    {
        if (! in_array($event->action, ['role.created', 'role.changed', 'role.reset'], true)) {
            return null;
        }
        $added = self::permissions($event, 'added', $names);
        $removed = self::permissions($event, 'removed', $names);

        return implode(' · ', array_filter([
            $added === '' ? null : __('Added: :list', ['list' => $added]),
            $removed === '' ? null : __('Removed: :list', ['list' => $removed]),
        ])) ?: null;
    }

    /** @return list<string> every action with a sentence */
    public static function actions(): array
    {
        return array_keys(self::definitions());
    }

    /** @return list<string> the actions of one group, for the Kind filter */
    public static function actionsOf(string $group): array
    {
        return array_keys(array_filter(self::definitions(), fn (array $definition): bool => $definition[0] === $group));
    }

    /** @return array<string, array{0: string, 1: Closure(AuditEvent, AuditNames): string}> */
    private static function definitions(): array
    {
        $subject = fn (AuditEvent $e): ?int => $e->subject_type === 'user' ? $e->subject_id : null;
        $user = fn (AuditEvent $e, AuditNames $n): array => ['u' => $n->person($subject($e))];
        $role = fn (AuditEvent $e, AuditNames $n): array => ['r' => $n->role($e->subject_type === 'role' ? $e->subject_id : null)];
        $organisation = fn (AuditEvent $e, AuditNames $n): array => ['o' => $n->organisation($e->tenant_id)];
        // DE-M1a (FR-1128): a round is known by its number, which the event carries itself.
        $round = fn (AuditEvent $e): array => ['n' => AuditNames::id($e, 'number') ?? '—'];
        $member = fn (AuditEvent $e, AuditNames $n): array => [
            'u' => $n->person(AuditNames::id($e, 'user_id')), 'r' => $n->role(AuditNames::id($e, 'role_id')),
        ];

        return [
            'sign_in.succeeded' => ['sign_in', fn (): string => __('Signed in')],
            'sign_in.failed' => ['sign_in', fn ($e, $n): string => $subject($e) === null
                ? __('Failed sign-in, unknown account')
                : __('Failed sign-in to the account of :u', $user($e, $n))],
            'sign_in.locked' => ['sign_in', fn ($e, $n): string => $subject($e) === null
                ? __('Sign-in locked after repeated failures, unknown account')
                : __('Sign-in locked after repeated failures: :u', $user($e, $n))],
            'sign_in.unlocked' => ['sign_in', fn ($e, $n): string => $subject($e) === null
                ? __('Unlocked the sign-in of an unknown account')
                : __('Unlocked the sign-in of :u', $user($e, $n))],

            'user.created' => ['accounts', fn ($e, $n): string => __('Created the account of :u', $user($e, $n))],
            'user.updated' => ['accounts', fn ($e, $n): string => match ([self::is($e, 'name'), self::is($e, 'email')]) {
                [true, true] => __('Changed the name and the email address of :u', $user($e, $n)),
                [true, false] => __('Changed the name of :u', $user($e, $n)),
                [false, true] => __('Changed the email address of :u', $user($e, $n)),
                default => __('Changed the account of :u', $user($e, $n)),
            }],
            'password.changed' => ['accounts', fn ($e, $n): string => $e->actor_user_id !== null && $e->actor_user_id === $subject($e)
                ? __('Changed their own password')
                : __('Changed the password of :u', $user($e, $n))],
            'mfa.enrolled' => ['accounts', fn (): string => __('Set up an authenticator app')],
            'mfa.disabled' => ['accounts', fn (): string => __('Removed their authenticator app')],
            'mfa.reset' => ['accounts', fn ($e, $n): string => __('Reset the authenticator app of :u', $user($e, $n))],
            'super_admin.given' => ['accounts', fn ($e, $n): string => __('Made :u a super admin', $user($e, $n))],
            'super_admin.removed' => ['accounts', fn ($e, $n): string => __('Withdrew the super admin mark from :u', $user($e, $n))],

            'tenant.created' => ['organisations', fn ($e, $n): string => self::is($e, 'synthetic')
                ? __('Created the test organisation :o', $organisation($e, $n))
                : __('Created the organisation :o', $organisation($e, $n))],
            'tenant.updated' => ['organisations', function ($e, $n) use ($organisation): string {
                $fields = array_keys(array_filter([
                    __('Name') => self::is($e, 'name'),
                    __('Language') => self::is($e, 'default_locale'),
                    __('Time zone') => self::is($e, 'timezone'),
                ]));

                return $fields === []
                    ? __('Changed the details of :o', $organisation($e, $n))
                    : __('Changed the details of :o: :fields', [...$organisation($e, $n), 'fields' => self::list($fields)]);
            }],
            'tenant.status_changed' => ['organisations', fn ($e, $n): string => match ($e->metadata['to'] ?? null) {
                'suspended' => __('Suspended :o', $organisation($e, $n)),
                'active' => __('Reactivated :o', $organisation($e, $n)),
                default => __('Changed the status of :o', $organisation($e, $n)),
            }],
            'tenant.opened' => ['organisations', fn ($e, $n): string => __('Opened :o without being a member', $organisation($e, $n))],

            'role.created' => ['roles', fn ($e, $n): string => __('Created the role :r', $role($e, $n))],
            'role.changed' => ['roles', fn ($e, $n): string => self::is($e, 'renamed')
                ? __('Changed the role :r, its name included', $role($e, $n))
                : __('Changed the role :r', $role($e, $n))],
            'role.reset' => ['roles', fn ($e, $n): string => __('Set the role :r back to its defaults', $role($e, $n))],
            'role.archived' => ['roles', fn ($e, $n): string => __('Archived the role :r', $role($e, $n))],

            'membership.created' => ['members', fn ($e, $n): string => __('Added :u as :r', $member($e, $n))],
            'membership.ended' => ['members', fn ($e, $n): string => __('Ended the membership of :u (:r)', $member($e, $n))],
            'membership.role_changed' => ['members', fn ($e, $n): string => __('Changed the role of :u: :from → :to', [
                'u' => $n->person(AuditNames::id($e, 'user_id')),
                'from' => $n->role(AuditNames::id($e, 'from_role_id')),
                'to' => $n->role(AuditNames::id($e, 'to_role_id')),
            ])],
            'ownership.named' => ['members', fn ($e, $n): string => __('Named :u as the owner', ['u' => $n->person(AuditNames::id($e, 'user_id'))])],
            'ownership.transferred' => ['members', fn ($e, $n): string => __('Transferred ownership from :from to :to', [
                'from' => $n->person(AuditNames::id($e, 'from_user_id')),
                'to' => $n->person(AuditNames::id($e, 'to_user_id')),
            ])],

            'feature.switched' => ['features', function ($e, $n): string {
                $feature = ['feature' => $n->feature($e->metadata['feature'] ?? null)];

                return match ([$e->metadata['enabled'] ?? null, $e->tenant_id !== null]) {
                    [true, true] => __('Switched on for the organisation: :feature', $feature),
                    [false, true] => __('Switched off for the organisation: :feature', $feature),
                    [true, false] => __('Switched on for the whole system: :feature', $feature),
                    [false, false] => __('Switched off for the whole system: :feature', $feature),
                    default => __('Switched: :feature', $feature),
                };
            }],

            'sign_in_method.switched' => ['security', function ($e): string {
                $method = ['method' => match ($e->metadata['method'] ?? null) {
                    SignInSecurity::APP => __('the authenticator app'),
                    SignInSecurity::EMAIL_CODE => __('email codes'),
                    default => '—',
                }];

                return match ($e->metadata['enabled'] ?? null) {
                    true => __('Switched on for the whole system: :method', $method),
                    false => __('Switched off for the whole system: :method', $method),
                    default => __('Switched: :method', $method),
                };
            }],
            'sign_in_minimum.changed' => ['security', function ($e, $n) use ($organisation): string {
                $levels = ['from' => self::level($e, 'from'), 'to' => self::level($e, 'to')];

                return match ($e->metadata['scope'] ?? null) {
                    'platform' => __("Changed the platform's minimum sign-in for :o: :from → :to", [...$organisation($e, $n), ...$levels]),
                    'own' => __("Changed the organisation's own minimum sign-in: :from → :to", $levels),
                    'super_admins' => __('Changed the super admin minimum: :from → :to', $levels),
                    default => __('Changed a minimum sign-in: :from → :to', $levels),
                };
            }],
            'mail_test.sent' => ['security', fn (): string => __('Sent a test email')],
            'mail_test.confirmed' => ['security', fn (): string => __('Confirmed the test email')],

            'label_round.started' => ['labelling', fn ($e): string => __('Started label round :n', $round($e))],
            'label_round.closed' => ['labelling', fn ($e): string => __('Closed label round :n', $round($e))],
        ];
    }

    private static function is(AuditEvent $event, string $key): bool
    {
        return ($event->metadata[$key] ?? null) === true;
    }

    private static function level(AuditEvent $event, string $key): string
    {
        $level = $event->metadata[$key] ?? null;

        return match (true) {
            $level === 0 => __('none'),
            is_int($level) => __('level :level', ['level' => $level]),
            default => '—',
        };
    }

    private static function permissions(AuditEvent $event, string $key, AuditNames $names): string
    {
        $keys = $event->metadata[$key] ?? null;

        return is_array($keys) ? self::list(array_map(fn (string $k): string => $names->permission($k), array_filter($keys, 'is_string'))) : '';
    }

    /** @param list<string> $items */
    private static function list(array $items): string
    {
        return implode(app()->isLocale('ar') ? '، ' : ', ', $items);
    }
}
