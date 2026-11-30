// Copyright 2026 YamamotoSoya
//
// Licensed under the Apache License, Version 2.0 (the "License");
// you may not use this file except in compliance with the License.
// You may obtain a copy of the License at
//
//     http://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing, software
// distributed under the License is distributed on an "AS IS" BASIS,
// WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
// See the License for the specific language governing permissions and
// limitations under the License.

#ifndef MANIPULATOR_BT__RESOURCE_LOCK_HPP_
#define MANIPULATOR_BT__RESOURCE_LOCK_HPP_

#include <chrono>
#include <map>
#include <string>

namespace manipulator_bt
{

/**
 * 資源（"arm" など）ごとに、いま誰が使っているかを覚える.
 *
 * アームを動かすスキルが2つ同時に動くと、コントローラは後から届いた軌道に
 * 従い、前の動作を黙って捨てる。BT はこれで「アームは1つずつ」を守る。
 *
 * 割り込まれた（halt された）スキルは、取り消しが終わるまで資源を手放さない。
 * 次のスキルは、前の動作が止まりきってから動き出す。取り消しが
 * release_timeout を過ぎても終わらなければ、強制的に手放す。
 *
 * BT の tick と同じスレッドからだけ使うので排他は要らない。
 */
class ResourceLock
{
public:
  using Clock = std::chrono::steady_clock;

  explicit ResourceLock(std::chrono::duration<double> release_timeout)
  : release_timeout_(release_timeout) {}

  // 空いていれば owner のものにして true。名前が空なら資源を使わない
  bool tryAcquire(const std::string & name, const void * owner)
  {
    if (name.empty()) {
      return true;
    }
    auto it = holders_.find(name);
    if (it != holders_.end() && it->second.owner != owner) {
      if (!it->second.releasing || Clock::now() - it->second.since < release_timeout_) {
        return false;
      }
      // 取り消しが終わらないまま時間切れ。止まった前提で次に渡す
      forced_ = true;
    }
    holders_[name] = Holder{owner, false, Clock::now()};
    return true;
  }

  void release(const std::string & name, const void * owner)
  {
    auto it = holders_.find(name);
    if (it != holders_.end() && it->second.owner == owner) {
      holders_.erase(it);
    }
  }

  // 取り消しを送った。終わるまで持ち続けるが、時間切れの計測を始める
  void markReleasing(const std::string & name, const void * owner)
  {
    auto it = holders_.find(name);
    if (it != holders_.end() && it->second.owner == owner) {
      it->second.releasing = true;
      it->second.since = Clock::now();
    }
  }

  // 直前の tryAcquire が強制的に取り上げたか（1回読むと消える）
  bool takeForcedFlag()
  {
    const bool forced = forced_;
    forced_ = false;
    return forced;
  }

private:
  struct Holder
  {
    const void * owner;
    bool releasing;
    Clock::time_point since;
  };

  std::chrono::duration<double> release_timeout_;
  std::map<std::string, Holder> holders_;
  bool forced_ = false;
};

}  // namespace manipulator_bt

#endif  // MANIPULATOR_BT__RESOURCE_LOCK_HPP_
