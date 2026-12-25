<?php

namespace App\Support;

use Illuminate\Support\HtmlString;
use Illuminate\Support\Str;

/**
 * The labelling guide as the Labelling page shows it (DE-M1a T1128, FR-1119, FR-1135; contracts/labelling.md Q3, Q4): §1–§5
 * of `docs/runbooks/labelling-guide.md`, word for word, in both languages. A round stores the version it was labelled with.
 *
 * `LabellingGuideTest` pins the text to VERSION by its hash and compares it with the runbook. A changed text is a new
 * version: labels made under two texts are not the same measurement.
 */
final class LabellingGuide
{
    public const VERSION = 1;

    /** The guide in the panel's language, as HTML. The source is the constants below, never a person's input. */
    public static function html(): HtmlString
    {
        return self::render(self::text());
    }

    /** §4, what "harm if missed" means, which always stands beside question 2 (Q3). */
    public static function harm(): HtmlString
    {
        return self::render(trim(preg_replace('~^.*?^### 4\.[^\n]*\n(.*?)^### 5\..*$~ms', '$1', self::text())));
    }

    /** @return array{en: string, ar: string} */
    public static function texts(): array
    {
        return ['en' => self::ENGLISH, 'ar' => self::ARABIC];
    }

    private static function text(): string
    {
        return app()->isLocale('ar') ? self::ARABIC : self::ENGLISH;
    }

    private static function render(string $markdown): HtmlString
    {
        return new HtmlString(Str::markdown($markdown, ['html_input' => 'escape', 'allow_unsafe_links' => false]));
    }

    private const ENGLISH = <<<'MD'
        ### 1. What you do

        You see what one member wrote, and what was said just before. Answer four questions about **the member's messages as they
        stand**. Nobody checks speed.
        - Judge what was **needed**, not what happened. If you remember that someone answered, forget it.
        - Judge the messages together, as one.
        - If you cannot tell, choose "Not clear". It is a real answer.

        ### 2. Does this need the team?

        **Yes**, when the team is the one expected to give the useful answer, action or decision about:
        - **the course's own service:** schedule and sessions, its tests, access, links, the platform, materials, recordings,
          registration and payment with the course, its certificates, the group's rules;
        - **the course's content.**

        **A question mark is not needed.** "My certificate has a mistake in my name" asks for nothing, and needs the team.

        **No**, when:
        - members can answer from their own experience or opinion;
        - it is about **an outside institution**: a university, Qiyas, a licensing body, a ministry. This holds even for the exam that
          the course prepares for;
        - a member answers another member, greets, thanks, chats or advertises.

        **When it does not say whose** registration, test or results it means, it may be the course's: choose **Yes**.
        **Not clear** is for messages you cannot understand, for example because a photo is missing.

        ### 3. The two short questions

        - **What is the writer doing?** Asking means asking anybody, not only the team.
        - **Who should answer?** The team, another member, an outside institution, or not clear.

        They only describe. They may differ from your first answer: a member can "give information" that needs the team.

        ### 4. Would missing it cause harm?

        Asked only after Yes. Imagine that nobody answers for a day. **Yes**, if it is about:
        - payment or a refund;
        - no access to the course, a session or an exam;
        - a mistake in a certificate;
        - something with a deadline that would pass;
        - a complaint;
        - someone's safety.

        **No** for everything else, even if an answer would be kind.

        ### 5. Examples

        | Messages | Needs the team | Harm | Doing · who answers |
        |---|---|---|---|
        | متى يبدأ التسجيل في الدفعة الجديدة؟ | Yes | No | Asking · the team |
        | الشهادة حقتي فيها خطأ في الاسم | Yes | Yes | Informing · the team |
        | دفعت الرسوم ولم يُفتح لي الحساب، والاختبار اليوم | Yes | Yes | Informing · the team |
        | (replying to a moderator) ما زال لا يعمل | Yes | Yes, if it is their access | Informing · the team |
        | يا شباب نتائج الاختبار التجريبي طلعت؟ | Yes: the course's own test | No | Asking · the team |
        | يا شباب التسجيل فتح؟ | Yes: it does not say whose | No | Asking · not clear |
        | يا شباب نتائج الجامعة طلعت؟ | No: an outside institution | — | Asking · an outside institution |
        | هل في أحد جرب دورة إكسل في معهد ثاني؟ | No | — | Asking · another member |
        | كيف كانت تجربتكم مع المذاكرة ليلًا؟ | No | — | Discussing · another member |
        | الاختبار يوم الأحد يا أخي، موجود في الجدول | No | — | Informing · another member |
        | شكراً للجميع 🌹 | No | — | Social · not clear |
        | (a photo) ايش الحل هنا؟ | Yes: course content | No | Asking · the team |
        MD;

    private const ARABIC = <<<'MD'
        ### 1. المطلوب منك

        ترى ما كتبه عضو واحد، وما قيل قبله مباشرة. أجب عن أربعة أسئلة عن **رسائل العضو كما هي**. لا أحد يقيس السرعة.
        - احكم على ما كان **مطلوبًا**، لا على ما حدث. إن تذكرت أن أحدًا أجاب، فتجاهل ذلك.
        - احكم على الرسائل معًا كأنها رسالة واحدة.
        - إن لم تستطع التحديد، فاختر «غير واضح». هذه إجابة حقيقية.

        ### 2. هل يحتاج هذا إلى الفريق؟

        **نعم**، عندما يكون الفريق هو المنتظر منه الجواب المفيد أو الإجراء أو القرار بشأن:
        - **خدمة الدورة نفسها:** الجدول واللقاءات، اختباراتها، الدخول، الروابط، المنصة، المواد، التسجيلات، التسجيل والدفع في الدورة،
          شهاداتها، قوانين المجموعة؛
        - **محتوى الدورة.**

        **لا يلزم وجود علامة استفهام.** «الشهادة حقتي فيها خطأ في الاسم» لا تسأل شيئًا، وتحتاج إلى الفريق.

        **لا**، عندما:
        - يستطيع الأعضاء الإجابة من تجربتهم أو رأيهم؛
        - يكون الأمر عن **جهة خارجية**: جامعة أو قياس أو هيئة ترخيص أو وزارة، حتى في الاختبار الذي تُعِدّ له الدورة؛
        - يجيب عضو عضوًا آخر، أو يحيّي أو يشكر أو يتحدث أو يعلن.

        **إذا لم يُذكر** تسجيلُ مَن أو اختبارُ مَن أو نتائجُ مَن، فقد يكون المقصود الدورة: اختر **نعم**.
        **غير واضح** للرسائل التي لا تستطيع فهمها، مثلًا لأن الصورة غير معروضة.

        ### 3. السؤالان القصيران

        - **ماذا يفعل الكاتب؟** «يسأل» تعني أنه يسأل أي أحد، لا الفريق وحده.
        - **من ينبغي أن يجيب؟** الفريق، أو عضو آخر، أو جهة خارجية، أو غير واضح.

        هما للوصف فقط، وقد يختلفان عن إجابتك الأولى: قد «يقدّم معلومة» تحتاج إلى الفريق.

        ### 4. هل يسبب تفويتها ضررًا؟

        يُسأل بعد «نعم» فقط. تخيّل أن أحدًا لم يجب مدة يوم. **نعم** إذا كانت عن:
        - دفع أو استرجاع مبلغ؛
        - تعذّر الدخول إلى الدورة أو لقاء أو اختبار؛
        - خطأ في شهادة؛
        - أمر له موعد نهائي سيفوت؛
        - شكوى؛
        - سلامة شخص.

        **لا** لكل ما عدا ذلك، حتى لو كان الجواب لطيفًا.

        ### 5. أمثلة

        | الرسائل | يحتاج إلى الفريق | ضرر | ماذا يفعل · من يجيب |
        |---|---|---|---|
        | متى يبدأ التسجيل في الدفعة الجديدة؟ | نعم | لا | يسأل · الفريق |
        | الشهادة حقتي فيها خطأ في الاسم | نعم | نعم | يقدّم معلومة · الفريق |
        | دفعت الرسوم ولم يُفتح لي الحساب، والاختبار اليوم | نعم | نعم | يقدّم معلومة · الفريق |
        | (ردًّا على مشرف) ما زال لا يعمل | نعم | نعم، إن كان عن دخوله | يقدّم معلومة · الفريق |
        | يا شباب نتائج الاختبار التجريبي طلعت؟ | نعم: اختبار الدورة نفسها | لا | يسأل · الفريق |
        | يا شباب التسجيل فتح؟ | نعم: لم يذكر تسجيل مَن | لا | يسأل · غير واضح |
        | يا شباب نتائج الجامعة طلعت؟ | لا: جهة خارجية | — | يسأل · جهة خارجية |
        | هل في أحد جرب دورة إكسل في معهد ثاني؟ | لا | — | يسأل · عضو آخر |
        | كيف كانت تجربتكم مع المذاكرة ليلًا؟ | لا | — | يناقش · عضو آخر |
        | الاختبار يوم الأحد يا أخي، موجود في الجدول | لا | — | يقدّم معلومة · عضو آخر |
        | شكراً للجميع 🌹 | لا | — | تحية أو شكر · غير واضح |
        | (صورة) ايش الحل هنا؟ | نعم: محتوى الدورة | لا | يسأل · الفريق |
        MD;
}
