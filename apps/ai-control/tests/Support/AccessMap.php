<?php

namespace Tests\Support;

use App\Filament\Pages\Alerts;
use App\Filament\Pages\AuditHistory;
use App\Filament\Pages\ChannelNumberDetails;
use App\Filament\Pages\Channels;
use App\Filament\Pages\ClassificationAccuracy;
use App\Filament\Pages\Features;
use App\Filament\Pages\Home;
use App\Filament\Pages\Inbox;
use App\Filament\Pages\Labelling;
use App\Filament\Pages\LabelRoundDetails;
use App\Filament\Pages\LabelRounds;
use App\Filament\Pages\LiveAttentionQueue;
use App\Filament\Pages\MetaAppDetails;
use App\Filament\Pages\MetaApps;
use App\Filament\Pages\PossibleViolations;
use App\Filament\Pages\Security;
use App\Filament\Pages\SystemAuditHistory;
use App\Filament\Pages\SystemHealth;
use App\Filament\Pages\SystemSecurity;
use App\Filament\Pages\WhatsappAccountDetails;
use App\Filament\Resources\AlertRules\Pages\CreateAlertRule;
use App\Filament\Resources\AlertRules\Pages\EditAlertRule;
use App\Filament\Resources\AlertRules\Pages\ListAlertRules;
use App\Filament\Resources\Incidents\Pages\ListIncidents;
use App\Filament\Resources\Incidents\Pages\ViewIncident;
use App\Filament\Resources\Members\Pages\ListMembers;
use App\Filament\Resources\ModelProfiles\Pages\CreateModelProfile;
use App\Filament\Resources\ModelProfiles\Pages\EditModelProfile;
use App\Filament\Resources\ModelProfiles\Pages\ListModelProfiles;
use App\Filament\Resources\Moderators\Pages\CreateModerator;
use App\Filament\Resources\Moderators\Pages\EditModerator;
use App\Filament\Resources\Moderators\Pages\ListModerators;
use App\Filament\Resources\Moderators\RelationManagers\AssignmentsRelationManager;
use App\Filament\Resources\Organisations\Pages\CreateOrganisation;
use App\Filament\Resources\Organisations\Pages\EditOrganisation;
use App\Filament\Resources\Organisations\Pages\ListOrganisations;
use App\Filament\Resources\Permissions\Pages\ListPermissions;
use App\Filament\Resources\Roles\Pages\CreateRole;
use App\Filament\Resources\Roles\Pages\EditRole;
use App\Filament\Resources\Roles\Pages\ListRoles;
use App\Filament\Resources\TelegramChats\Pages\EditTelegramChat;
use App\Filament\Resources\TelegramChats\Pages\ListTelegramChats;
use App\Filament\Resources\TelegramChats\RelationManagers\TeamRelationManager;
use App\Filament\Resources\Users\Pages\CreateUser;
use App\Filament\Resources\Users\Pages\EditUser;
use App\Filament\Resources\Users\Pages\ListUsers;
use App\Livewire\InboxConversation;

/**
 * Contract X2's table, as data (PF-M3.1 T927, D-PF-71). AccessWalkTest compares it, in both directions, with what
 * the panel really has. PermissionMatrixTest is driven by the same list. 'platform' is the super admin mark, null is X3.
 * Adding a screen, an action or a public method means adding it here with the permission that guards it.
 */
final class AccessMap
{
    public const PLATFORM = 'platform';

    /** Every page, resource page and relation manager of the panel, and the permission to see it. */
    public const PAGES = [
        Home::class => null,
        LiveAttentionQueue::class => 'attention.view',
        ListIncidents::class => 'incidents.view',
        ViewIncident::class => 'incidents.view',
        PossibleViolations::class => 'possible_violations.view',
        ClassificationAccuracy::class => 'classification_accuracy.view',
        Alerts::class => 'alerts.view',
        ListAlertRules::class => 'alert_rules.view',
        CreateAlertRule::class => 'alert_rules.manage',
        EditAlertRule::class => 'alert_rules.manage',
        ListTelegramChats::class => 'telegram_groups.view',
        EditTelegramChat::class => 'telegram_groups.view',
        TeamRelationManager::class => 'telegram_groups.view',
        ListModerators::class => 'moderators.view',
        EditModerator::class => 'moderators.view',
        CreateModerator::class => 'moderators.manage',
        AssignmentsRelationManager::class => 'moderators.view',
        ListMembers::class => 'members.manage',
        Security::class => 'security.manage',
        AuditHistory::class => 'audit.view',
        // DE-M1a (contract X).
        Labelling::class => 'labels.create',
        LabelRounds::class => 'label_rounds.manage',
        LabelRoundDetails::class => 'label_rounds.manage',
        // PF-M4b (022 contracts/channels-panel.md P).
        Channels::class => 'channels.manage',
        // CM-M2 (023 contracts/channels-panel.md P2, P3).
        ChannelNumberDetails::class => 'channels.manage',
        WhatsappAccountDetails::class => 'channels.manage',
        // CM-M3 (024 contracts/inbox-page.md P1).
        Inbox::class => 'inbox.view',
        MetaApps::class => self::PLATFORM,
        MetaAppDetails::class => self::PLATFORM,
        Features::class => self::PLATFORM,
        SystemSecurity::class => self::PLATFORM,
        SystemHealth::class => self::PLATFORM,
        SystemAuditHistory::class => self::PLATFORM,
        ListRoles::class => 'role_permissions.manage',
        CreateRole::class => 'role_permissions.manage',
        EditRole::class => 'role_permissions.manage',
        ListModelProfiles::class => self::PLATFORM,
        CreateModelProfile::class => self::PLATFORM,
        EditModelProfile::class => self::PLATFORM,
        ListUsers::class => self::PLATFORM,
        CreateUser::class => self::PLATFORM,
        EditUser::class => self::PLATFORM,
        ListOrganisations::class => self::PLATFORM,
        CreateOrganisation::class => self::PLATFORM,
        EditOrganisation::class => self::PLATFORM,
        ListPermissions::class => self::PLATFORM,
    ];

    /**
     * The parts of pages and the permission of each (CM-M3 F183). A part has to ask for it at every call, because the panel does not.
     *
     * @var array<class-string, string>
     */
    public const PARTS = [
        // CM-M3 (024 contracts/inbox-page.md P4).
        InboxConversation::class => 'inbox.view',
    ];

    /**
     * The addresses after `/admin/{organisation}` that the matrix opens, with the permission that opens each.
     * The record pages are reached from these through a row.
     */
    public const SCREENS = [
        '/live-attention-queue' => 'attention.view',
        '/incidents' => 'incidents.view',
        '/possible-violations' => 'possible_violations.view',
        '/classification-accuracy' => 'classification_accuracy.view',
        '/alerts' => 'alerts.view',
        '/alert-rules' => 'alert_rules.view',
        '/telegram-chats' => 'telegram_groups.view',
        '/moderators' => 'moderators.view',
        '/members' => 'members.manage',
        '/roles' => 'role_permissions.manage',
        '/security' => 'security.manage',
        '/audit-history' => 'audit.view',
        '/labelling' => 'labels.create',
        '/label-rounds' => 'label_rounds.manage',
        '/channels' => 'channels.manage',
        '/inbox' => 'inbox.view',
        '/meta-apps' => self::PLATFORM,
        '/features' => self::PLATFORM,
        '/system-security' => self::PLATFORM,
        '/system-health' => self::PLATFORM,
        '/system-audit-history' => self::PLATFORM,
        '/model-profiles' => self::PLATFORM,
        '/users' => self::PLATFORM,
        '/organisations' => self::PLATFORM,
        '/permissions' => self::PLATFORM,
    ];

    /** The page behind each address above, for replaying a forged update. */
    public const SCREEN_PAGES = [
        '/live-attention-queue' => LiveAttentionQueue::class,
        '/incidents' => ListIncidents::class,
        '/possible-violations' => PossibleViolations::class,
        '/classification-accuracy' => ClassificationAccuracy::class,
        '/alerts' => Alerts::class,
        '/alert-rules' => ListAlertRules::class,
        '/telegram-chats' => ListTelegramChats::class,
        '/moderators' => ListModerators::class,
        '/members' => ListMembers::class,
        '/roles' => ListRoles::class,
        '/security' => Security::class,
        '/audit-history' => AuditHistory::class,
        '/labelling' => Labelling::class,
        '/label-rounds' => LabelRounds::class,
        '/channels' => Channels::class,
        '/inbox' => Inbox::class,
        '/meta-apps' => MetaApps::class,
        '/features' => Features::class,
        '/system-security' => SystemSecurity::class,
        '/system-health' => SystemHealth::class,
        '/system-audit-history' => SystemAuditHistory::class,
        '/model-profiles' => ListModelProfiles::class,
        '/users' => ListUsers::class,
        '/organisations' => ListOrganisations::class,
        '/permissions' => ListPermissions::class,
    ];

    /** Every named custom action, and the permission it needs. Standard create, edit and delete go through policies. */
    public const ACTIONS = [
        'dismiss_not_a_question' => 'attention.manage',
        'dismiss_member_discussion' => 'attention.manage',
        'dismiss_member_answered' => 'attention.manage',
        'dismiss_message_removed' => 'attention.manage',
        'open_item_by_hand' => 'attention.manage',
        'open_incident' => 'incidents.open',
        'flag_message' => 'incidents.open',
        'acknowledge_incident' => 'incidents.acknowledge',
        'resolve_incident' => 'incidents.resolve',
        'close_false_positive' => 'incidents.close_false_positive',
        'use_as_alert_destination' => 'alert_destination.manage',
        'stop_using_as_alert_destination' => 'alert_destination.manage',
        'add_member' => 'group_teams.manage',
        'add_to_group' => 'group_teams.manage',
        'end_membership' => 'group_teams.manage',
        'replace_membership' => 'group_teams.manage',
        'addMember' => 'members.manage',
        'changeRole' => 'members.manage',
        'endMembership' => 'members.manage',
        'makeOwner' => 'members.manage',
        'reset_role' => 'role_permissions.manage',
        'archive_role' => 'role_permissions.manage',
        'set_own_minimum' => 'security.manage',
        'save_label' => 'labels.create',
        'correct_last_label' => 'labels.create',
        'start_label_round' => 'label_rounds.manage',
        'settle_disagreement' => 'label_rounds.manage',
        'export_label_counts' => 'label_rounds.manage',
        'close_label_round' => 'label_rounds.manage',
        'add_number' => 'channels.manage',
        'edit_number' => 'channels.manage',
        'switch_sending' => 'channels.manage',
        'register_number' => 'channels.manage',
        'send_test_message' => 'channels.manage',
        'test_connection' => 'channels.manage',
        'connect_account' => 'channels.manage',
        'subscribe_again' => 'channels.manage',
        'read_templates' => 'channels.manage',
        'more_templates' => 'channels.manage',
        'pause_number' => 'channels.manage',
        'resume_number' => 'channels.manage',
        'disconnect_number' => 'channels.manage',
        'reconnect_number' => 'channels.manage',
        'add_whatsapp_account' => 'channels.manage',
        'edit_whatsapp_account' => 'channels.manage',
        'connect_through_app' => 'channels.manage',
        'choose_token' => 'channels.manage',
        'send_through_app' => 'channels.manage',
        'end_connection' => 'channels.manage',
        'add_access_token' => 'channels.manage',
        'set_access_token' => 'channels.manage',
        'revoke_access_token' => 'channels.manage',
        'add_own_app' => 'channels.manage',
        // On an own app; on a platform app the same acts need the super admin mark (022 contract A).
        'rename_meta_app' => 'channels.manage',
        'switch_meta_app' => 'channels.manage',
        'set_app_secret' => 'channels.manage',
        'end_former_secret' => 'channels.manage',
        'revoke_app_secret' => 'channels.manage',
        'make_verify_token' => 'channels.manage',
        'revoke_verify_token' => 'channels.manage',
        'switch_webhook_address' => 'channels.manage',
        'switch_receiving' => 'channels.manage',
        'look_for_owner_again' => self::PLATFORM,
        'suspend_account' => self::PLATFORM,
        'resume_account' => self::PLATFORM,
        'add_platform_app' => self::PLATFORM,
        'give_app' => self::PLATFORM,
        'withdraw_app' => self::PLATFORM,
        'set_platform_minimum' => self::PLATFORM,
        'switch_system_feature' => self::PLATFORM,
        'switch_organisation_feature' => self::PLATFORM,
        'switch_app' => self::PLATFORM,
        'switch_email_code' => self::PLATFORM,
        'send_test_email' => self::PLATFORM,
        'confirm_test_email' => self::PLATFORM,
        'set_super_admin_minimum' => self::PLATFORM,
        'nameOwner' => self::PLATFORM,
        'suspend' => self::PLATFORM,
        'reactivate' => self::PLATFORM,
        'reset_authenticator' => self::PLATFORM,
        'unlock_sign_in' => self::PLATFORM,
        // The code form of the sign-in page (PF-M3.1 T954): it works before there is a person, so no permission holds it (X3).
        'resend' => null,
        // The language in the user's menu: everybody's own choice, outside `app/Filament`, seen since CM-M3 (2027-01-01).
        'locale' => null,
    ];

    /**
     * The public methods our own page classes declare, because a browser can call them (D-PF-71). Each is guarded by
     * its page's canAccess() on every update; the matrix replays one of them as a person without the permission.
     * Since CM-M3 (2027-01-01) the methods of the parts are here too.
     */
    public const METHODS = [
        Home::class => ['getTitle', 'getWidgets'],
        Alerts::class => ['getTitle', 'table'],
        ClassificationAccuracy::class => [
            'getTitle', 'mount', 'groupOptions', 'blocks', 'volume', 'ruleBaseline', 'modelKeptQuestions',
            'dismissalBreakdown', 'attentionVolume', 'attentionOperatorAdded', 'attentionBlocks', 'intentBreakdown', 'ratio',
        ],
        LiveAttentionQueue::class => [
            'getTitle', 'mount', 'table', 'figuresByGroup', 'figuresByModerator', 'humanDuration', 'p90Display', 'shareDisplay',
        ],
        PossibleViolations::class => ['getTitle', 'table'],
        ListIncidents::class => [
            'mount', 'figuresByGroup', 'figuresByModerator', 'viaDisplay', 'totalFigures', 'humanDuration', 'p90Display',
            'shareDisplay', 'openerLabel', 'latencyRows',
        ],
        EditRole::class => ['getSubheading'],
        Security::class => ['getTitle', 'content'],
        Features::class => ['getTitle', 'content', 'table'],
        SystemSecurity::class => ['getTitle', 'content'],
        SystemHealth::class => ['getTitle', 'content', 'table'],
        AuditHistory::class => ['getTitle', 'content', 'table'],
        SystemAuditHistory::class => ['getTitle', 'content', 'table'],
        Labelling::class => ['getTitle', 'mount', 'form', 'content', 'save'],
        LabelRounds::class => ['getTitle', 'content', 'table'],
        LabelRoundDetails::class => ['mount', 'getTitle', 'getBreadcrumbs', 'content', 'table'],
        // `dehydrateHandlesSecrets` empties typed secrets, and `dehydrateHoldsRowActions` refuses an action that the person may
        // not do. So a call from a browser does no harm.
        Channels::class => ['getTitle', 'dehydrateHandlesSecrets', 'dehydrateHoldsRowActions'],
        ChannelNumberDetails::class => ['mount', 'getTitle', 'getBreadcrumbs', 'dehydrateHandlesSecrets', 'dehydrateHoldsRowActions'],
        WhatsappAccountDetails::class => ['mount', 'getTitle', 'getBreadcrumbs', 'dehydrateHandlesSecrets', 'dehydrateHoldsRowActions'],
        MetaApps::class => ['getTitle', 'table', 'dehydrateHandlesSecrets', 'dehydrateHoldsRowActions'],
        MetaAppDetails::class => ['mount', 'getTitle', 'getBreadcrumbs', 'dehydrateHandlesSecrets', 'dehydrateHoldsRowActions'],
        // `updated` only brings the list back to its first 30.
        Inbox::class => ['getTitle', 'getHeading', 'mount', 'updated', 'showMore'],
        InboxConversation::class => ['boot', 'mount', 'showEarlier', 'send', 'templates', 'sendTemplate', 'setState', 'take', 'assign', 'cancel', 'mark', 'clearMark', 'uploadAddress', 'render'],
        EditModerator::class => ['save', 'saveFormComponentOnly', 'form'],
        EditTelegramChat::class => ['save', 'saveFormComponentOnly', 'form'],
        AssignmentsRelationManager::class => ['form', 'table'],
        TeamRelationManager::class => ['form', 'table'],
    ];
}
