<?php

namespace App\Support;

/**
 * What a message template needs, and whether it has it (CM-M2 FR-1536, FR-1547; specs/023 contracts/sending.md M4, M5). The same as
 * Python's `app/domain/communication/templates.py`, which decides when the message leaves; both are held to
 * `tests/fixtures/meta/template_values.json`.
 */
final readonly class TemplateValues
{
    /** Meta's longest text of a template. Whether a value fits its place, Meta says. */
    public const MOST_CHARS = 1024;

    private const PLACE = '/\{\{\s*([A-Za-z0-9_]+)\s*\}\}/u';

    private const FILE_HEADERS = ['IMAGE' => 'image', 'DOCUMENT' => 'document'];

    /** Buttons that need nothing from us. Those for codes, catalogues, flows and calls need more than this system can give. */
    private const PLAIN_BUTTONS = ['QUICK_REPLY', 'PHONE_NUMBER'];

    private function __construct(
        /** "image" or "document", if its title is a file. */
        public ?string $file,
        /** @var list<string> */
        public array $header,
        /** @var list<string> the names of its values, or their numbers in order */
        public array $body,
        /** @var array<int, string> the place of each button with a value in its address => the value's name */
        public array $buttons,
    ) {}

    /** Null for a template that we cannot send: it has a part that we do not know. */
    public static function of(mixed $components): ?self
    {
        $file = null;
        $header = $body = $buttons = [];
        foreach (is_array($components) ? $components : [null] as $part) {
            $type = is_array($part) ? $part['type'] ?? null : null;
            if ($type === 'HEADER' && ($part['format'] ?? null) === 'TEXT') {
                $header = self::values($part['text'] ?? null);
            } elseif ($type === 'HEADER') {
                $format = $part['format'] ?? null;
                $file = is_string($format) ? self::FILE_HEADERS[$format] ?? null : null;
                if ($file === null) {
                    return null;
                }
            } elseif ($type === 'BODY') {
                $body = self::values($part['text'] ?? null);
            } elseif ($type === 'BUTTONS') {
                $buttons = self::ofButtons($part['buttons'] ?? null);
                if ($buttons === null) {
                    return null;
                }
            } elseif ($type !== 'FOOTER') {
                return null;
            }
        }

        return count($header) > 1 ? null : new self($file, $header, $body, $buttons);
    }

    /**
     * P2: nothing is missing and nothing is too much. `$file` is the kind of the one that goes with it, if there is one.
     *
     * @param  array<string, mixed>  $params
     */
    public function fit(array $params, ?string $file): bool
    {
        $given = $params['body'] ?? [];

        return $this->file === $file
            && array_diff(array_keys($params), ['header', 'body', 'buttons']) === []
            && self::inOrder($this->header, $params['header'] ?? [])
            && ($this->isNumbered() && self::inOrder($this->body, $given) || self::byName($this->body, $given))
            && self::byName(array_keys($this->buttons), $params['buttons'] ?? []);
    }

    /** @return array<string, string> the fields of a form for its values => their labels */
    public function fields(): array
    {
        $fields = [];
        foreach ($this->header as $name) {
            $fields['header'] = __('Title: :value', ['value' => self::shown($name)]);
        }
        foreach ($this->body as $place => $name) {
            $fields["body_{$place}"] = self::shown($name);
        }
        foreach ($this->buttons as $place => $name) {
            $fields["button_{$place}"] = __('Link of button :number: :value', ['number' => $place + 1, 'value' => self::shown($name)]);
        }

        return $fields;
    }

    /**
     * What was typed into those fields, as `template_params` has it.
     *
     * @param  array<string, mixed>  $typed
     * @return array<string, array<array-key, string>>
     */
    public function params(array $typed): array
    {
        $value = fn (string $field): string => trim(is_string($typed[$field] ?? null) ? $typed[$field] : '');
        $body = array_map(fn (int $place): string => $value("body_{$place}"), array_keys($this->body));

        return array_filter([
            'header' => array_map(fn (): string => $value('header'), $this->header),
            'body' => $this->isNumbered() ? $body : array_combine($this->body, $body),
            'buttons' => array_combine(array_keys($this->buttons), array_map(fn (int $place): string => $value("button_{$place}"), array_keys($this->buttons))),
        ]);
    }

    /** @param array<string, array<array-key, string>> $params the places of the buttons are names, also the first ones */
    public static function json(array $params): string
    {
        if (isset($params['buttons'])) {
            $params['buttons'] = (object) $params['buttons'];
        }

        return json_encode((object) $params, JSON_THROW_ON_ERROR | JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
    }

    /**
     * The text of a template with the values that go with it (CM-M3 FR-1613; specs/024 contracts/inbox-page.md C6): title, text and last line. A value that is
     * missing leaves its name standing.
     */
    public static function finished(mixed $components, mixed $params): string
    {
        $texts = [];
        foreach (is_array($components) ? $components : [] as $part) {
            $text = is_array($part) ? $part['text'] ?? null : null;
            if (! is_string($text)) {
                continue;
            }
            $given = is_array($params) ? $params[['HEADER' => 'header', 'BODY' => 'body'][$part['type']] ?? ''] ?? [] : [];
            $given = is_array($given) ? $given : [];
            if (array_is_list($given)) {
                $names = array_slice(self::values($text), 0, count($given));
                $given = array_combine($names, array_slice($given, 0, count($names)));
            }
            // In one pass, so a value that looks like the name of another one stays as it is.
            $texts[] = preg_replace_callback(self::PLACE, fn (array $found): string => is_string($given[$found[1]] ?? null) ? $given[$found[1]] : $found[0], $text);
        }

        return implode("\n\n", $texts);
    }

    /**
     * The same text for a page on which somebody fills in the values (CM-M3 FR-1626; specs/024 contracts/inbox-page.md E7): what stands fast, and between it
     * the names of `fields()`. So the page shows what will leave, and knows nothing of places.
     *
     * @return list<string|array{field: string}>
     */
    public function pieces(mixed $components): array
    {
        $pieces = [];
        foreach (is_array($components) ? $components : [] as $part) {
            if (! is_string($part['text'] ?? null)) {
                continue;
            }
            $fields = match ($part['type']) {
                'HEADER' => array_fill_keys($this->header, 'header'),
                'BODY' => array_map(fn (int $place): string => "body_{$place}", array_flip($this->body)),
                default => [],
            };
            $pieces[] = $pieces === [] ? '' : "\n\n";
            foreach (preg_split(self::PLACE, $part['text'], flags: PREG_SPLIT_DELIM_CAPTURE) as $place => $found) {
                $pieces[] = $place % 2 === 0 ? $found : (isset($fields[$found]) ? ['field' => $fields[$found]] : self::shown($found));
            }
        }

        return array_values(array_filter($pieces, fn (string|array $piece): bool => $piece !== ''));
    }

    private function isNumbered(): bool
    {
        return array_filter($this->body, fn (string $name): bool => ! ctype_digit($name)) === [];
    }

    private static function shown(string $name): string
    {
        return '{{'.$name.'}}';
    }

    /** @return list<string> each once: those with numbers in their order, the others as they come */
    private static function values(mixed $text): array
    {
        preg_match_all(self::PLACE, is_string($text) ? $text : '', $found);
        $names = array_values(array_unique($found[1]));
        if (array_filter($names, fn (string $name): bool => ! ctype_digit($name)) === []) {
            sort($names, SORT_NUMERIC);
        }

        return $names;
    }

    /** @return array<int, string>|null */
    private static function ofButtons(mixed $items): ?array
    {
        if (! is_array($items) || ! array_is_list($items)) {
            return null;
        }
        $wanted = [];
        foreach ($items as $place => $button) {
            $type = is_array($button) ? $button['type'] ?? null : null;
            if ($type === 'URL') {
                $names = self::values($button['url'] ?? null);
                if (count($names) > 1) {
                    return null;
                }
                $wanted += $names === [] ? [] : [$place => $names[0]];
            } elseif (! in_array($type, self::PLAIN_BUTTONS, true)) {
                return null;
            }
        }

        return $wanted;
    }

    /** @param list<string> $names */
    private static function inOrder(array $names, mixed $given): bool
    {
        return is_array($given) && array_is_list($given) && count($given) === count($names) && array_all($given, self::isGood(...));
    }

    /** @param list<string|int> $names */
    private static function byName(array $names, mixed $given): bool
    {
        return is_array($given) && count($given) === count($names) && array_diff(array_keys($given), $names) === [] && array_all($given, self::isGood(...));
    }

    private static function isGood(mixed $value): bool
    {
        return is_string($value) && preg_match('/\S/u', $value) === 1 && mb_strlen($value) <= self::MOST_CHARS;
    }
}
