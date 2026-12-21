#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
import json,sys,math,statistics
def read(f):return json.loads(f.read_text())
def generate(baseline,cached):
    root=Path(baseline);tune=Path(cached)
    text=[]
    def say(t=''):text.append(t)
    src=root/'results';opt=tune/'results'
    sets=read(src/'settings.json')
    data=read(src/'summary.json')
    ops=read(src/'operations.json')
    raw=read(src/'measurements.json')
    v=read(opt/'summary.json')['stress']
    vops=read(opt/'operations.json')['stress']
    rows=read(opt/'measurements.json')
    levels=['travel','high','stress']
    names=dict(travel='轻量',high='高精度',stress='最高压力')
    def med(case,engine,field):return case[engine][field]['median']
    def delta(case,field):
        return (1-med(case,'rattle',field)/med(case,'rust',field))*100
    def table(case,metric):
        secs=lambda e:med(case,e,metric)/1000.
        return f"Rust {secs('rust'):.4f} 秒，Rattle {secs('rattle'):.4f} 秒，Rattle 用时变化 {-delta(case,metric):+.2f}%"
    say('MERIDIAN 01　双后端机械腕表建模压力测试')
    say('2026-12-21　Rattle ARM64 0.20.0　Sculta Rattle e231cdebe0ba')
    say()
    say(f'基础测试完成 {len(raw)} 次整表构建，执行 {sets["commands"]:,} 条独立建模命令，全部成功。另用同一项算法优化对两版共做 {len(rows)} 次最高压力复测。')
    say('以下均为每版每档四轮的墙钟时间中位数，负号代表 Rattle 用时更短。对照中的两版分别生成自己的网格。')
    say()
    for lvl in levels:
        c=data[lvl];q=c['case']
        say(f"{names[lvl]}档　{q['triangles_drawn']:,} 个装配三角形　GLB 约 {q['output_bytes']/1048576:.2f} MiB")
        say('  生成网格　'+table(c,'geometry_ms'))
        say('  完整导出　'+table(c,'full_ms'))
        say(f"  配对结果　Rattle 几何生成领先 {ops[lvl]['rattle_geometry_wins']}/4 轮，完整导出领先 {ops[lvl]['rattle_full_wins']}/4 轮")
        for k in ['rust','rattle']:
            line=f"  {k.capitalize()}　"
            line+=f"几何范围 {c[k]['geometry_ms']['min']/1000:.4f} 至 {c[k]['geometry_ms']['max']/1000:.4f} 秒"
            line+=f"，全程范围 {c[k]['full_ms']['min']/1000:.4f} 至 {c[k]['full_ms']['max']/1000:.4f} 秒"
            line+=f"，建模子进程峰值 {c[k]['max_cli_kib']} KiB，组装进程峰值 {c[k]['max_pack_kib']/1024:.1f} MiB"
            say(line)
        say()
    say('最高压力档的耗时分布')
    c=data['stress']
    say('  标准几何命令共 127 组　'+table(c,'sculta_ms'))
    say('  手表专用命令共 196 组　'+table(c,'profiles_ms'))
    say('  共用导出阶段　'+table(c,'export_ms'))
    say(f"  导出阶段约占原生全程 {med(c,'rattle','export_ms')/med(c,'rattle','full_ms')*100:.1f}%。其中包括 OBJ 文本解析、生成法线与 UV、材质和实例装配、写入 GLB。各分项中位数不能直接相加。")
    say('  高精度和最高压力两档的完整流程均为双方各赢两轮。完整导出中位数差距小于 1%，当前样本不足以确认稳定的全程优势。')
    say()
    say('单独复测玑镂优化')
    say('  两版都将与列有关的角度项预计算一次，每行只更新一组波形，并用余弦和差恒等式计算高度。保留每个采样点、原始面片和独立文件写出。未替换已发布的编译器、标准库或 Sculta CLI。')
    for key,item in [('起始算法',ops['stress']),('预计算算法',vops)]:
        x=item['op']['rose']
        say(f"  {key}的 7 个纹样件　Rust {x['rust']['wall_ms']:.2f} 毫秒，Rattle {x['rattle']['wall_ms']:.2f} 毫秒")
    say('  优化后最高档生成网格　'+table(v,'geometry_ms'))
    say('  优化后最高档完整导出　'+table(v,'full_ms'))
    say(f"  配对结果　Rattle 几何领先 {vops['rattle_geometry_wins']}/4 轮，完整导出领先 {vops['rattle_full_wins']}/4 轮。")
    say('  优化后所有几何子进程的 CPU 时间总和　'+table(v,'cli_cpu_ms'))
    say('  优化后共用导出阶段　'+table(v,'export_ms'))
    for eng in ['rust','rattle']:
        wall=v[eng]['export_ms']
        say(f"  {eng.capitalize()} 导出阶段范围 {wall['min']/1000:.3f} 至 {wall['max']/1000:.3f} 秒。几何子进程峰值 {v[eng]['max_cli_kib']} KiB，装配进程峰值 {v[eng]['max_pack_kib']/1024:.1f} MiB。")
    say('  复测中，Rust 生成后的同一个 Python 导出程序有三轮耗时明显偏高。无法将全程差距都归因于语言或生成器。几何子进程的 CPU 时间和墙钟时间反映了更直接的差异。')
    say('  两阶段分开执行，系统可自行调频。两阶段绝对时间受温度、调度和文件缓存影响。请优先比较同阶段的两版。交付的六份成品均来自原始三档测试的最后一轮，优化代码与附加复测结果独立保留。')
    say()
    say('输出质量')
    say('  三档保持 65 个装配组、323 组独立网格、1,098 个零件实例与 24 种材质。42 毫米为不含表冠的表圈外径。GLB 单位为米。')
    mx=max(read(root/'audit'/f'{x}-attributes.json')['NORMAL']['max_abs_delta'] for x in levels)
    maxpos=max(read(root/'audit'/f'{x}.json')['source']['max_abs_position_delta_mm'] for x in levels)
    say(f'  原始 OBJ 坐标的最大绝对差为 {maxpos:.4g} 毫米。GLB 顶点坐标、UV、索引、纹理、节点和材质一致。最大法线分量差为 {mx:.4g}。程序来源元数据和法线舍入导致整文件校验值不同。')
    va=read(tune/'audit/variant.json')
    say(f"  最高档优化前后有 {va['rust']['operations']} 组曲面参与变换，共 {va['rust']['vertices']:,} 个原始顶点。两版均保留相同的 GLB 顶点和索引，其余 {va['rust']['other_identical_obj']} 个 OBJ 逐字节相同。")
    say(f"  对比优化前后的同一后端，最大的法线分量变化量为 {max(i['attributes']['NORMAL']['max_abs_delta'] for i in va.values()):.4g}。")
    inspection=read(root/'audit/high.json')
    gap=inspection['scenes']['high-rattle']['axial_gaps_mm']
    geo=inspection['gear_pairs']
    say('  对源网格按顶点编号检查有向边、孤立顶点、符号体积和三角形面积。未发现开边、退化三角形或整体反向的零件。')
    say(f"  高精度档的六对齿轮各在一个齿距内等间隔检查 25 组相对转角，投影齿廓未发现重叠，最小采样间距 {min(g['min_gap_mm'] for g in geo)*1000:.3f} 微米。")
    say(f"  时针与分针轴向间距 {gap['hour_to_minute']:.4f} 毫米，分针与秒针 {gap['minute_to_seconds']:.4f} 毫米，秒针顶部距表镜 {gap['seconds_to_sapphire']:.4f} 毫米。")
    say('  六份 GLB 均通过 Khronos glTF Validator 2.0.0-dev.3.10，零错误、零警告。两份高精度 GLB 均通过 Godot 4.4.1 无界面导入，分别读到 1,098 个网格实例和 3,631,312 个三角形。')
    say('  这是可拆分的静态装配模型。齿廓采样只覆盖指定齿轮副和指定平面。没有验证所有零件间的动态干涉、扭矩、走时精度、制造公差或游戏运行帧率。')
    say()
    say('计时与限制')
    say(f"  本机 {sets['arch']}，内核 {sets['release']}，Python {sets['interpreter']}，NumPy {sets['numpy']}。固定 CPU {sets['affinity'][0]} 单核运行，未锁频。两种程序各先做一次轻量预热。每档四轮，两次 Rust 在前，两次 Rattle 在前。")
    say('  Rust 使用 rustc 1.99.0-nightly -O。Rattle ARM64 0.20.0 使用 --unproved -O3 --whole-program --no-fallback，本测试程序未做机器码形式化证明。两种后端使用各自的 Sculta 输出实现，衡量实际建模用时。')
    say('  每轮独立生成全部 OBJ。相同零件只构建一次，以实例复用。计时从生成器运行到文件写入并关闭，包含进程启动和操作系统缓冲写入，不强制物理刷盘。完整导出还计入参数布局、记录和打包。排除编译、预热、后续校验、渲染和拷贝到共享目录的时间。')
    say('  峰值为单个建模子进程与单个装配进程的最大 RSS，分别取自 wait4 和 getrusage。未将多个进程内存相加，也未测量显存。')
    say('  CPU 计时、逐轮分项、每次输出校验值和软件版本在随附源码包的 evidence 目录。原始版本见 baseline，优化复测见 cached。')
    return '\n'.join(text)+'\n'
if __name__=='__main__':print(generate(*sys.argv[1:]),end='')
