import type { GiftConfig } from '@shared/types/gift'

// Fallback copy — mirrors the site_content seed (gift.* text) so guest-facing
// screens render complete, correct wording even before /gifts/config resolves (G-15).
export const GIFT_CONFIG_TEXT_FALLBACK: Pick<
  GiftConfig,
  | 'ceremony_confirmation_message'
  | 'confirmation_intro'
  | 'acknowledgement_text'
  | 'disclaimer_text'
  | 'result_festive_title'
  | 'result_festive_body'
  | 'result_somber_title'
  | 'result_somber_body'
  | 'result_failure_title'
  | 'result_failure_hint'
> = {
  ceremony_confirmation_message: 'لطفاً پیش از پرداخت، از صحیح بودن مراسم انتخابی اطمینان حاصل کنید. این هدیه پس از پرداخت قابل بازگشت نیست.',
  confirmation_intro: 'پرداخت همیاری شما برای مراسم با اطلاعات زیر می‌باشد',
  acknowledgement_text: 'اطلاعات مراسم را خواندم و با آگاهی کامل از مقررات {disclaimer} آیینو صحت آن را تایید می‌کنم',
  disclaimer_text: 'پلتفرم آیینو صرفاً ابزاری برای انتقال امن وجوه میان میهمان و میزبان است و مسئولیتی در قبال برگزاری واقعی مراسم یا تعهدات میزبان ندارد. با تایید این جزئیات و ادامه تراکنش، اقرار می‌نمایید که هویت میزبان و تمامی اطلاعات مربوط به مراسم را بررسی و تایید کرده‌اید و آگاه هستید که وجه پرداخت شده پس از تایید درگاه، غیرقابل استرداد است.',
  result_festive_title: 'مبلغ هدیه شما با موفقیت ثبت شد. تائید پرداخت شما بوسیله پیامک به اطلاع میزبان خواهد رسید.',
  result_festive_body: 'از اینکه آیینو را برای پرداخت هدیه خود انتخاب کردید از شما صمیمانه متشکریم.',
  result_somber_title: 'مبلغ همیاری شما با موفقیت ثبت شد. تائید پرداخت شما بوسیله پیامک به اطلاع میزبان خواهد رسید.',
  result_somber_body: 'از اینکه آیینو را برای پرداخت هدیه خود انتخاب کردید از شما صمیمانه متشکریم.',
  result_failure_title: 'پرداخت ناموفق بود، لطفا دوباره اقدام کنید.',
  result_failure_hint: 'مشکلی در پرداخت رخ داد — لطفاً دوباره تلاش کنید',
}
