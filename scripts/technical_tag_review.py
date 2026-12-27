"""技术复核建议，不替代用户签收。依据本地配料；时间须另行核实。"""
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# 按固定抽检表顺序：辣度、餐次、荤素、角色、难度、依据。
REVIEWS = [
    (0,"lunch,dinner","vegetarian","side",1,"白菜麻酱凉拌"),
    (None,"lunch,dinner","vegetarian","side",1,"辣椒油可选，辣度随版本变化"),
    (2,"lunch,dinner","vegetarian","main,staple",4,"全麦面与鹰嘴豆粉，含青辣椒"),
    (None,"lunch,dinner","unknown","staple",1,"半成品配方不清"),
    (0,"lunch,dinner","meat","main",3,"猪肉红烧；原料解析含杂项"),
    (0,"breakfast,lunch,dinner","mixed","main,staple",2,"米饭鸡蛋，火腿可选"),
    (0,"breakfast","vegetarian","staple",1,"吐司配果酱"),
    (0,"snack","vegetarian","snack",2,"咖啡椰奶凝固甜品"),
    (None,"lunch,dinner","mixed","main",2,"肥牛蔬菜咖喱块，辣度取决于咖喱"),
    (0,"lunch,dinner","mixed","main,staple",3,"咸肉青菜米饭"),
    (0,"lunch,dinner","vegetarian","side",2,"豆角需充分加热"),
    (None,"lunch,dinner","meat","main",3,"牛肉与香料，辣度受椒种影响"),
    (0,"breakfast,lunch,dinner","mixed","main,staple",2,"腊肠鸡蛋米饭"),
    (0,"breakfast","mixed","side",1,"微波鸡蛋"),
    (None,"lunch,dinner","unknown","main,staple",4,"馅料不明确，手工和面包制"),
    (0,"breakfast","mixed","staple",3,"面饼加鸡蛋火腿"),
    (0,"breakfast,lunch,dinner","mixed","main,staple",2,"米饭鸡蛋虾和午餐肉"),
    (0,"snack","vegetarian","snack",2,"乳品水果甜品，原料表不完整"),
    (0,"snack","vegetarian","snack",1,"柠檬饮品"),
    (0,"breakfast","vegetarian","staple",2,"糯米红枣桂圆粥"),
    (None,"lunch,dinner","meat","main",3,"排条裹粉炸制，椒盐不等同辣椒"),
    (0,"lunch,dinner","vegetarian","side",3,"玉米淀粉椒盐"),
    (3,"lunch,dinner","vegetarian","side",2,"干辣椒油泼调料"),
    (2,"lunch,dinner","mixed","side",2,"鸡蛋加小米辣"),
    (0,"snack","vegetarian","snack",2,"红茶炼乳牛奶"),
    (0,"snack","vegetarian","snack",2,"石榴糖浆与酒的饮品，含酒精"),
    (0,"lunch,dinner","vegetarian","side",2,"花菜蒜炒"),
    (0,"lunch,dinner","vegetarian","side",1,"菠菜蒜炒"),
    (0,"lunch,dinner","meat","main",2,"虾仁清炒"),
    (2,"lunch,dinner","meat","main",3,"烤鱼含干辣椒花椒"),
    (0,"snack","vegetarian","unknown",3,"炒糖色为调味半成品，非独立菜"),
    (0,"snack","vegetarian","snack",3,"鸡蛋面粉红柚蛋糕"),
    (0,"lunch,dinner","meat","main",3,"猪蹄红烧"),
    (2,"lunch,dinner","vegetarian","main,staple",3,"芸豆米饭含红辣椒粉"),
    (0,"lunch,dinner","mixed","main",3,"鸡蛋芝士培根"),
    (0,"breakfast,lunch,dinner","vegetarian","staple",2,"葱油面"),
    (0,"lunch,dinner","meat","main",4,"海参需预先泡发"),
    (0,"lunch,dinner","vegetarian","side",1,"西兰花蒜炒"),
    (0,"lunch,dinner","vegetarian","unknown",1,"酱油蘸汁非主菜"),
    (0,"lunch,dinner","meat","main",2,"虾和黄油煎制"),
    (None,"lunch,dinner","unknown","staple",2,"袋装配料与辣油可变"),
    (0,"breakfast,lunch,dinner","mixed","main,staple",2,"番茄鸡蛋面，非辣青椒"),
    (0,"lunch,dinner","mixed","side",2,"西葫芦鸡蛋"),
    (2,"lunch,dinner","meat","main",3,"蟹和豆瓣酱，辣度随酱变化"),
    (2,"lunch,dinner","meat","main",3,"啤酒鱼含辣椒酱"),
    (0,"snack","vegetarian","snack",2,"棉花糖坚果饼干甜点"),
    (2,"lunch,dinner","mixed","main,side",3,"茄子肉末豆瓣酱"),
    (None,"lunch,dinner","meat","main",3,"鲤鱼白菜，干辣椒可不放"),
    (2,"lunch,dinner","unknown","staple",2,"荞麦面加麻辣底料，配料解析不完整"),
    (0,"lunch,dinner","meat","main",3,"牛柳黑胡椒不等于辣椒"),
]


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with (ROOT / "eval/tag_audit.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    # 绑定固定抽样顺序，避免抽样变动后错配。
    import hashlib
    digest = hashlib.sha256(json.dumps([r["菜名"] for r in rows], ensure_ascii=False).encode()).hexdigest()
    if digest != NAME_DIGEST or len(rows) != len(REVIEWS):
        raise SystemExit("抽样菜名或顺序已变更，请重新核对")
    with args.output.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["菜名","建议辣度","建议餐次","建议荤素","建议角色","建议难度","核对依据","来源类型"])
        for row, review in zip(rows, REVIEWS):
            writer.writerow([row["菜名"], *review, "本地配料步骤与技术判断，非人工签收"])


NAME_DIGEST = "bc5fa90ced1034c9ad6fff24e879a979ba1259b001a40a801965888af42e93e0"

if __name__ == "__main__":
    main()
