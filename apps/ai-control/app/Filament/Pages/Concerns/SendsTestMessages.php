<?php

namespace App\Filament\Pages\Concerns;

use App\Models\MessageTemplate;
use App\Services\TestMessageService;
use App\Support\Permission;
use App\Support\ReplyResult;
use App\Support\TemplateValues;
use Filament\Actions\Action;
use Filament\Forms\Components\FileUpload;
use Filament\Forms\Components\Hidden;
use Filament\Forms\Components\Select;
use Filament\Forms\Components\Textarea;
use Filament\Forms\Components\TextInput;
use Filament\Schemas\Components\Component;
use Filament\Schemas\Components\Group;
use Filament\Schemas\Components\Utilities\Get;
use Filament\Schemas\Components\Utilities\Set;
use Illuminate\Support\Collection;
use Illuminate\Support\HtmlString;
use Illuminate\Support\Str;
use Livewire\Attributes\Locked;
use Livewire\Features\SupportFileUploads\FileUploadConfiguration;
use Livewire\Features\SupportFileUploads\TemporaryUploadedFile;

/**
 * The form "Send a test message" on the page of a number (CM-M2 FR-1543, specs/023 contracts/channels-panel.md A5–A8). What it
 * offers is asked again by the service.
 */
trait SendsTestMessages
{
    /** R9: whose result the page shows, until it is left. */
    #[Locked]
    public ?int $testMessageId = null;

    /** @var Collection<int, MessageTemplate>|null */
    private ?Collection $templates = null;

    private function testMessageAction(): Action
    {
        $is = fn (string $kind): \Closure => fn (Get $get): bool => $get('kind') === $kind;
        $people = fn (Get $get, string $search = ''): array => app(TestMessageService::class)
            ->people($this->shown(), $get('kind') === TestMessageService::TEMPLATE, $search);

        return Action::make('send_test_message')
            ->label(__('Send a test message'))
            ->authorize(Permission::ChannelsManage->value)
            ->fillForm(fn (): array => ['request' => (string) Str::uuid(), 'kind' => TestMessageService::TEXT])
            ->schema([
                Hidden::make('request'),
                Select::make('kind')->label(__('Kind'))->required()->native(false)->selectablePlaceholder(false)->live()
                    ->options([
                        TestMessageService::TEXT => __('Text'),
                        TestMessageService::FILE => __('Image or document'),
                        TestMessageService::TEMPLATE => __('Template'),
                    ])
                    ->afterStateUpdated(fn (Set $set) => $set('to', null)),
                Select::make('template')->label(__('Template'))->required()->native(false)->live()->visible($is(TestMessageService::TEMPLATE))
                    ->options(fn (): array => $this->templates()->map(fn (MessageTemplate $template): string => $template->title())->all())
                    ->helperText(fn (Get $get): ?HtmlString => self::asWritten($this->template($get('template'))?->text())),
                Select::make('to')->label(__('To'))->required()->searchable()
                    ->options(fn (Get $get): array => $people($get))
                    ->getSearchResultsUsing(fn (string $search, Get $get): array => $people($get, $search))
                    ->getOptionLabelUsing(fn (mixed $value): ?string => app(TestMessageService::class)->personName($this->shown(), (int) $value))
                    ->helperText(__('Who wrote to this number in the last 24 hours. A template can go to everybody who ever wrote to it.')),
                Textarea::make('text')->label(__('Message'))->required()->maxLength(4096)->rows(3)
                    ->extraInputAttributes(['dir' => 'auto'])->visible($is(TestMessageService::TEXT)),
                Group::make(fn (Get $get): array => $this->valueFields($this->template($get('template'))?->values()))
                    ->statePath('values')->visible($is(TestMessageService::TEMPLATE)),
                FileUpload::make('file')->label(__('Image or document'))->required()->storeFiles(false)->previewable(false)->maxSize(102_400)
                    ->visible(fn (Get $get): bool => $get('kind') === TestMessageService::FILE
                        || $get('kind') === TestMessageService::TEMPLATE && $this->template($get('template'))?->values()?->file !== null),
                Textarea::make('caption')->label(__('Caption'))->maxLength(1024)->rows(2)
                    ->extraInputAttributes(['dir' => 'auto'])->visible($is(TestMessageService::FILE)),
            ])
            ->action(function (Action $action, array $data, TestMessageService $messages): void {
                $file = ($data['file'] ?? null) instanceof TemporaryUploadedFile ? $data['file'] : null;
                $this->testMessageId = $this->outcome($action, fn () => $messages->send(
                    self::person(), self::organisation(), $this->numberId, (string) ($data['request'] ?? ''), [
                        'kind' => $data['kind'], 'contact' => (int) $data['to'], 'text' => $data['text'] ?? $data['caption'] ?? null,
                        'file' => $file, 'template' => $data['template'] ?? null, 'values' => $data['values'] ?? [],
                    ]), __(ReplyResult::STATES['queued']))->getKey();
                if ($file !== null) { // A6. Livewire's note beside it holds the file's name.
                    FileUploadConfiguration::storage()->delete([$path = FileUploadConfiguration::path($file->getFilename()), "{$path}.json"]);
                }
            });
    }

    /** @return list<Component> */
    private function valueFields(?TemplateValues $values): array
    {
        $fields = [];
        foreach ($values?->fields() ?? [] as $name => $label) {
            $fields[] = TextInput::make($name)->label($label)->required()->maxLength(TemplateValues::MOST_CHARS)->extraInputAttributes(['dir' => 'auto']);
        }

        return $fields;
    }

    /** @return Collection<int, MessageTemplate> */
    private function templates(): Collection
    {
        return $this->templates ??= app(TestMessageService::class)->templates($this->shown());
    }

    private function template(mixed $id): ?MessageTemplate
    {
        return blank($id) ? null : $this->templates()->get((int) $id);
    }

    private static function asWritten(?string $text): ?HtmlString
    {
        return blank($text) ? null : new HtmlString('<span dir="auto" style="white-space: pre-wrap;">'.e($text).'</span>');
    }
}
