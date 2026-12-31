<?php

namespace Tests\Feature;

use App\Support\TemplateValues;
use PHPUnit\Framework\Attributes\DataProvider;
use Tests\TestCase;

/**
 * CM-M2 T1550 (FR-1536, FR-1547; specs/023 contracts/sending.md M4, M5): the panel asks for the same values that the worker wants. Both
 * read the cases of `tests/fixtures/meta/template_values.json`.
 */
class TemplateValuesTest extends TestCase
{
    /** @return array<string, array{array<string, mixed>}> */
    public static function cases(): array
    {
        $cases = json_decode(file_get_contents(__DIR__.'/../../../ai-api/tests/fixtures/meta/template_values.json'), true, flags: JSON_THROW_ON_ERROR);

        return array_map(fn (array $case): array => [$case], array_column($cases, null, 'name'));
    }

    #[DataProvider('cases')]
    public function test_the_same_answers_as_the_worker(array $case): void
    {
        $values = TemplateValues::of($case['components']);
        if ($case['needs'] === null) {
            $this->assertNull($values);

            return;
        }
        $this->assertSame(['buttons' => array_column($case['needs']['buttons'], 1, 0)] + $case['needs'], [
            'buttons' => $values->buttons, 'file' => $values->file, 'header' => $values->header, 'body' => $values->body,
        ]);
        foreach (['good' => true, 'bad' => false] as $list => $fits) {
            foreach ($case[$list] as $given) {
                $this->assertSame($fits, $values->fit($given['params'], $given['file']), json_encode($given));
            }
        }
    }

    /** What a person types into the fields fits the template, and is what the worker expects. */
    #[DataProvider('cases')]
    public function test_the_form_gives_what_fits(array $case): void
    {
        $values = TemplateValues::of($case['components']);
        if ($values === null) {
            $this->assertNull($case['needs']);

            return;
        }
        $fields = $values->fields();
        $this->assertCount(count($values->header) + count($values->body) + count($values->buttons), $fields);
        $typed = array_map(fn (string $label): string => " value of {$label} ", $fields);
        $this->assertTrue($values->fit($values->params($typed), $values->file));
        foreach (array_keys($fields) as $missing) {
            $this->assertFalse($values->fit($values->params([...$typed, $missing => ' ']), $values->file), $missing);
        }
    }

    public function test_the_fields_and_their_order(): void
    {
        $values = TemplateValues::of([
            ['type' => 'HEADER', 'format' => 'TEXT', 'text' => 'Hello {{1}}'],
            ['type' => 'BODY', 'text' => 'Your course {{2}} starts on {{1}}.'],
            ['type' => 'BUTTONS', 'buttons' => [['type' => 'QUICK_REPLY'], ['type' => 'URL', 'url' => 'https://school.example/{{1}}']]],
        ]);
        $this->assertSame(['header' => 'Title: {{1}}', 'body_0' => '{{1}}', 'body_1' => '{{2}}', 'button_1' => 'Link of button 2: {{1}}'], $values->fields());
        $params = $values->params(['header' => 'Sara', 'body_1' => 'Arabic', 'body_0' => ' Sunday ', 'button_1' => 'a/b']);
        $this->assertSame(['header' => ['Sara'], 'body' => ['Sunday', 'Arabic'], 'buttons' => [1 => 'a/b']], $params);
        $this->assertSame('{"header":["Sara"],"body":["Sunday","Arabic"],"buttons":{"1":"a/b"}}', TemplateValues::json($params));
        $this->assertSame('{"buttons":{"0":"x"}}', TemplateValues::json(['buttons' => [0 => 'x']]));
        $this->assertSame('{}', TemplateValues::json([]));
    }
}
