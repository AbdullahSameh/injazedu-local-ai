<?php

namespace App\Support;

/**
 * The 31 permissions: 21 of revision 0016 (data-model §4, D-PF-69), `audit.view` of 0017, the two labelling ones of 0018,
 * `channels.manage` of 0021 and the six of the inbox of 0023.
 * A misspelt key is an error here, and PermissionCatalogueTest compares this list with the `capabilities` table.
 *
 * `screenPermission()` names the permission that shows the screen an action lives on. A role that gets
 * the action in the form gets this one with it (R9). A permission that is itself a screen's permission
 * answers with itself.
 */
enum Permission: string
{
    case AttentionView = 'attention.view';
    case AttentionManage = 'attention.manage';
    case IncidentsView = 'incidents.view';
    case IncidentsOpen = 'incidents.open';
    case IncidentsAcknowledge = 'incidents.acknowledge';
    case IncidentsResolve = 'incidents.resolve';
    case IncidentsCloseFalsePositive = 'incidents.close_false_positive';
    case PossibleViolationsView = 'possible_violations.view';
    case ClassificationAccuracyView = 'classification_accuracy.view';
    case AlertsView = 'alerts.view';
    case AlertRulesView = 'alert_rules.view';
    case AlertRulesManage = 'alert_rules.manage';
    case AlertDestinationManage = 'alert_destination.manage';
    case TelegramGroupsView = 'telegram_groups.view';
    case TelegramGroupsManage = 'telegram_groups.manage';
    case GroupTeamsManage = 'group_teams.manage';
    case ModeratorsView = 'moderators.view';
    case ModeratorsManage = 'moderators.manage';
    case MembersManage = 'members.manage';
    case RolePermissionsManage = 'role_permissions.manage';
    case SecurityManage = 'security.manage';
    case AuditView = 'audit.view';
    case ChannelsManage = 'channels.manage';
    case LabelsCreate = 'labels.create';
    case LabelRoundsManage = 'label_rounds.manage';
    case InboxView = 'inbox.view';
    case InboxReply = 'inbox.reply';
    case InboxAssign = 'inbox.assign';
    case InboxAgreements = 'inbox.agreements';
    case InboxMarkedDocuments = 'inbox.marked_documents';
    case InboxManage = 'inbox.manage';

    public function screenPermission(): self
    {
        return match ($this) {
            self::AttentionManage => self::AttentionView,
            self::IncidentsOpen, self::IncidentsAcknowledge, self::IncidentsResolve,
            self::IncidentsCloseFalsePositive => self::IncidentsView,
            self::AlertRulesManage => self::AlertRulesView,
            self::AlertDestinationManage, self::TelegramGroupsManage, self::GroupTeamsManage => self::TelegramGroupsView,
            self::ModeratorsManage => self::ModeratorsView,
            // `inbox.manage` has screens of its own: Labels and Quick replies.
            self::InboxReply, self::InboxAssign, self::InboxAgreements, self::InboxMarkedDocuments => self::InboxView,
            default => $this,
        };
    }

    /** The management permissions only an owner or a super admin may hand out (R5). */
    public function isManagement(): bool
    {
        return in_array($this, [
            self::MembersManage, self::RolePermissionsManage, self::SecurityManage, self::AuditView, self::ChannelsManage,
        ], true);
    }

    /** @return list<string> */
    public static function keys(): array
    {
        return array_map(fn (self $permission): string => $permission->value, self::cases());
    }
}
